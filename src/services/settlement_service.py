"""
分成计算与对账服务编排。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Tuple

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.config import settings
from src.models import (
    ActualSettlement,
    ContractRule,
    DailyRevenue,
    ReconciliationResult,
    SettlementCalcResult,
    ValidationResult,
)
from src.reconciliation import ReconciliationConfig, build_reconciliation_df
from src.settlement import build_settlement_calc_df, deduplicate_daily_revenue


@dataclass(frozen=True)
class SettlementSummary:
    """阶段 5 运行结果摘要。"""

    calc_total: int
    calc_success: int
    calc_failed: int
    recon_total: int
    recon_exception: int
    recon_matched: int


def _load_daily_revenue_df(session: Session) -> pd.DataFrame:
    stmt = select(
        DailyRevenue.date,
        DailyRevenue.store_id,
        DailyRevenue.gross_revenue,
        DailyRevenue.refund_amount,
        DailyRevenue.net_revenue,
        DailyRevenue.upload_time,
        DailyRevenue.ingest_batch_id,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=["date", "store_id", "gross_revenue", "refund_amount", "net_revenue", "upload_time", "ingest_batch_id"],
    )


def _load_contract_df(session: Session) -> pd.DataFrame:
    stmt = select(
        ContractRule.store_id,
        ContractRule.share_ratio,
        ContractRule.contract_start_date,
        ContractRule.contract_end_date,
        ContractRule.min_share_amount,
        ContractRule.max_share_amount,
        ContractRule.contract_status,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=[
            "store_id",
            "share_ratio",
            "contract_start_date",
            "contract_end_date",
            "min_share_amount",
            "max_share_amount",
            "contract_status",
        ],
    )


def _load_validation_df(session: Session, batch_id: Optional[str] = None) -> pd.DataFrame:
    stmt = select(
        ValidationResult.id,
        ValidationResult.batch_id,
        ValidationResult.date,
        ValidationResult.store_id,
        ValidationResult.validation_status,
        ValidationResult.error_reason,
    )
    if batch_id:
        stmt = stmt.where(ValidationResult.batch_id == batch_id)
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=["id", "batch_id", "date", "store_id", "validation_status", "error_reason"],
    )


def _load_actual_df(session: Session) -> pd.DataFrame:
    stmt = select(
        ActualSettlement.date,
        ActualSettlement.store_id,
        ActualSettlement.actual_share_amount,
        ActualSettlement.settlement_status,
        ActualSettlement.bank_auth_status,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=["date", "store_id", "actual_share_amount", "settlement_status", "bank_auth_status"],
    )


def _prepare_latest_validation(validation_df: pd.DataFrame) -> pd.DataFrame:
    """同一 store+date 取最新验收结果。"""
    if validation_df.empty:
        return validation_df.copy()
    work = validation_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    work = work.sort_values("id").drop_duplicates(subset=["date", "store_id"], keep="last")
    return work


def _build_contract_valid_no_calc_exceptions(
    revenue_df: pd.DataFrame,
    contract_df: pd.DataFrame,
    calc_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    识别：合同有效但未生成分成。

    口径：去重后收入记录满足（合同有效 + 净收入>0），但 calc 中无 SUCCESS 记录。
    """
    if revenue_df.empty or contract_df.empty:
        return pd.DataFrame(columns=["date", "store_id", "recon_status", "recon_reason"])

    rev = deduplicate_daily_revenue(revenue_df)
    rev["date"] = pd.to_datetime(rev["date"], errors="coerce").dt.date
    rev["net_revenue"] = pd.to_numeric(rev["net_revenue"], errors="coerce").fillna(0.0)

    con = contract_df.copy()
    con["contract_start_date"] = pd.to_datetime(con["contract_start_date"], errors="coerce").dt.date
    con["contract_end_date"] = pd.to_datetime(con["contract_end_date"], errors="coerce").dt.date

    scope = rev.merge(con, on="store_id", how="left")
    scope = scope[
        (scope["contract_status"] == "ACTIVE")
        & (scope["date"] >= scope["contract_start_date"])
        & (scope["date"] <= scope["contract_end_date"])
        & (scope["net_revenue"] > 0)
    ][["date", "store_id"]].drop_duplicates()

    success_calc = calc_df[calc_df["calc_status"] == "SUCCESS"][["date", "store_id"]].drop_duplicates() if not calc_df.empty else pd.DataFrame(columns=["date", "store_id"])
    missing = scope.merge(success_calc, on=["date", "store_id"], how="left", indicator=True)
    missing = missing[missing["_merge"] == "left_only"][["date", "store_id"]]

    if missing.empty:
        return pd.DataFrame(columns=["date", "store_id", "expected_share_amount", "actual_share_amount", "diff_amount", "recon_status", "recon_reason"])

    missing["expected_share_amount"] = 0.0
    missing["actual_share_amount"] = 0.0
    missing["diff_amount"] = 0.0
    missing["recon_status"] = "EXCEPTION"
    missing["recon_reason"] = "CONTRACT_VALID_BUT_NO_CALC"
    return missing[
        [
            "date",
            "store_id",
            "expected_share_amount",
            "actual_share_amount",
            "diff_amount",
            "recon_status",
            "recon_reason",
        ]
    ]


def _replace_settlement_calc_table(session: Session, calc_df: pd.DataFrame) -> None:
    """重建 settlement_calc_result，便于演示重复运行。"""
    session.execute(delete(SettlementCalcResult))
    if calc_df.empty:
        return

    records: List[SettlementCalcResult] = []
    for _, row in calc_df.iterrows():
        records.append(
            SettlementCalcResult(
                date=row["date"] if pd.notna(row["date"]) else date.today(),
                store_id=str(row["store_id"]),
                expected_share_amount=float(row["expected_share_amount"]),
                calc_status=str(row["calc_status"]),
                calc_reason=str(row["calc_reason"]),
            )
        )
    session.add_all(records)


def _replace_reconciliation_table(session: Session, recon_df: pd.DataFrame) -> None:
    """重建 reconciliation_result，便于演示重复运行。"""
    session.execute(delete(ReconciliationResult))
    if recon_df.empty:
        return

    records: List[ReconciliationResult] = []
    for _, row in recon_df.iterrows():
        records.append(
            ReconciliationResult(
                date=row["date"] if pd.notna(row["date"]) else date.today(),
                store_id=str(row["store_id"]),
                expected_share_amount=float(row["expected_share_amount"]),
                actual_share_amount=float(row["actual_share_amount"]),
                diff_amount=float(row["diff_amount"]),
                recon_status=str(row["recon_status"]),
                recon_reason=str(row["recon_reason"]),
            )
        )
    session.add_all(records)


def run_settlement_and_reconciliation(
    session: Session,
    validation_batch_id: Optional[str] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, SettlementSummary]:
    """
    执行“应分计算 + 对账”全流程，并写回结果表。
    """
    revenue_df = _load_daily_revenue_df(session)
    contract_df = _load_contract_df(session)
    validation_df = _prepare_latest_validation(_load_validation_df(session, batch_id=validation_batch_id))
    actual_df = _load_actual_df(session)

    calc_df = build_settlement_calc_df(
        revenue_df=revenue_df,
        contract_df=contract_df,
        validation_df=validation_df,
    )
    _replace_settlement_calc_table(session, calc_df)

    recon_df = build_reconciliation_df(
        calc_df=calc_df,
        actual_df=actual_df,
        config=ReconciliationConfig(diff_threshold=settings.recon_diff_threshold),
    )
    no_calc_df = _build_contract_valid_no_calc_exceptions(revenue_df=revenue_df, contract_df=contract_df, calc_df=calc_df)
    if not no_calc_df.empty:
        recon_df = pd.concat([recon_df, no_calc_df], ignore_index=True)
        recon_df = recon_df.drop_duplicates(subset=["date", "store_id"], keep="first")

    _replace_reconciliation_table(session, recon_df)

    summary = SettlementSummary(
        calc_total=len(calc_df),
        calc_success=int((calc_df["calc_status"] == "SUCCESS").sum()) if not calc_df.empty else 0,
        calc_failed=int((calc_df["calc_status"] == "FAILED").sum()) if not calc_df.empty else 0,
        recon_total=len(recon_df),
        recon_exception=int((recon_df["recon_status"] == "EXCEPTION").sum()) if not recon_df.empty else 0,
        recon_matched=int((recon_df["recon_status"] == "MATCHED").sum()) if not recon_df.empty else 0,
    )
    return calc_df, recon_df, summary

