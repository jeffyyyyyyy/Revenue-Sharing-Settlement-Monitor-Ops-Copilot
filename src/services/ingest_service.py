"""
数据接入与验收服务。

职责：
1. 从 CSV / 数据库读取 daily_revenue 源数据
2. 调用 validators 完成规则校验
3. 写入 validation_result 结果表
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd
from sqlalchemy import and_, distinct, select
from sqlalchemy.orm import Session

from src.config import settings
from src.models import DailyRevenue, StoreMaster, ValidationResult
from src.validators import ValidationConfig, validate_daily_revenue_df


@dataclass(frozen=True)
class IngestSummary:
    """接入验收统计摘要。"""

    batch_id: str
    total_rows: int
    passed_rows: int
    failed_rows: int
    delayed_rows: int


def _load_from_csv(csv_path: str | Path) -> pd.DataFrame:
    """读取外部 CSV。"""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")
    return pd.read_csv(path)


def _load_from_simulated_table(session: Session, batch_id: Optional[str] = None) -> pd.DataFrame:
    """读取数据库中的模拟 daily_revenue。"""
    stmt = select(
        DailyRevenue.date,
        DailyRevenue.store_id,
        DailyRevenue.gross_revenue,
        DailyRevenue.refund_amount,
        DailyRevenue.net_revenue,
        DailyRevenue.upload_time,
        DailyRevenue.source_file,
        DailyRevenue.ingest_batch_id,
    )
    if batch_id:
        stmt = stmt.where(DailyRevenue.ingest_batch_id == batch_id)

    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["date", "store_id", "gross_revenue", "refund_amount", "net_revenue", "upload_time", "source_file", "ingest_batch_id"])


def _get_valid_store_ids(session: Session) -> List[str]:
    """读取门店主数据中的 store_id。"""
    stmt = select(StoreMaster.store_id)
    return list(session.execute(stmt).scalars().all())


def _get_existing_pairs(
    session: Session,
    target_dates: Iterable[date],
    store_ids: Iterable[str],
    exclude_batch_id: Optional[str] = None,
) -> List[Tuple[date, str]]:
    """
    查询结果表里已存在的 (date, store_id)，用于防止重复验收写入。
    """
    date_list = list(set(target_dates))
    store_id_list = list(set(store_ids))
    if not date_list or not store_id_list:
        return []

    stmt = select(distinct(ValidationResult.date), ValidationResult.store_id).where(
        and_(
            ValidationResult.date.in_(date_list),
            ValidationResult.store_id.in_(store_id_list),
        )
    )
    if exclude_batch_id:
        stmt = stmt.where(ValidationResult.batch_id != exclude_batch_id)
    return [(row[0], row[1]) for row in session.execute(stmt).all()]


def _clear_batch(session: Session, batch_id: str) -> None:
    """清理同一批次已有验收结果，支持重复演示。"""
    session.query(ValidationResult).filter(ValidationResult.batch_id == batch_id).delete()


def run_ingestion_validation(
    session: Session,
    source: str = "simulated",
    batch_id: Optional[str] = None,
    csv_path: Optional[str] = None,
) -> Tuple[pd.DataFrame, IngestSummary]:
    """
    执行接入与验收流程。

    Args:
        session: 数据库会话
        source: 数据来源，支持 simulated / csv
        batch_id: 结果批次号（为空则自动生成）
        csv_path: source=csv 时必填
    """
    if source not in {"simulated", "csv"}:
        raise ValueError("source must be one of: simulated, csv")

    if source == "csv":
        if not csv_path:
            raise ValueError("csv_path is required when source='csv'")
        raw_df = _load_from_csv(csv_path)
        default_batch = f"CSV_{Path(csv_path).stem}"
    else:
        raw_df = _load_from_simulated_table(session=session)
        default_batch = "SIMULATED_BATCH"

    if raw_df.empty:
        summary = IngestSummary(
            batch_id=batch_id or default_batch,
            total_rows=0,
            passed_rows=0,
            failed_rows=0,
            delayed_rows=0,
        )
        return pd.DataFrame(), summary

    final_batch_id = batch_id or default_batch
    valid_store_ids = _get_valid_store_ids(session)
    _clear_batch(session, final_batch_id)

    target_dates = [_d.date() if isinstance(_d, pd.Timestamp) else _d for _d in pd.to_datetime(raw_df["date"], errors="coerce") if pd.notna(_d)]
    target_store_ids = [str(x) for x in raw_df["store_id"].dropna().tolist()]
    existing_pairs = _get_existing_pairs(
        session,
        target_dates=target_dates,
        store_ids=target_store_ids,
        exclude_batch_id=final_batch_id,
    )

    validation_df = validate_daily_revenue_df(
        df=raw_df,
        valid_store_ids=valid_store_ids,
        existing_date_store_pairs=existing_pairs,
        config=ValidationConfig(upload_deadline_hour=settings.upload_deadline_hour),
    )

    records = []
    for _, row in validation_df.iterrows():
        records.append(
            ValidationResult(
                batch_id=final_batch_id,
                date=row["date"] if pd.notna(row["date"]) else date.today(),
                store_id=str(row["store_id"]),
                validation_status=str(row["validation_status"]),
                error_reason=str(row["error_reason"]),
            )
        )

    session.add_all(records)

    passed_rows = int((validation_df["validation_status"] == "PASSED").sum())
    failed_rows = int((validation_df["validation_status"] == "FAILED").sum())
    delayed_rows = int(validation_df["error_reason"].fillna("").str.contains("UPLOAD_DELAYED").sum())
    summary = IngestSummary(
        batch_id=final_batch_id,
        total_rows=len(validation_df),
        passed_rows=passed_rows,
        failed_rows=failed_rows,
        delayed_rows=delayed_rows,
    )
    return validation_df, summary


def get_validation_summary_df(session: Session, batch_id: Optional[str] = None) -> pd.DataFrame:
    """读取验收结果明细，供页面展示。"""
    stmt = select(
        ValidationResult.batch_id,
        ValidationResult.date,
        ValidationResult.store_id,
        ValidationResult.validation_status,
        ValidationResult.error_reason,
    )
    if batch_id:
        stmt = stmt.where(ValidationResult.batch_id == batch_id)
    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["batch_id", "date", "store_id", "validation_status", "error_reason"])

