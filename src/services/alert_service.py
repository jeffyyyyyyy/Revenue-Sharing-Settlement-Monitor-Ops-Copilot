"""
异常预警服务编排。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import md5
from typing import List, Optional, Tuple

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.alerts import (
    AlertConfig,
    build_bank_auth_invalid_alerts,
    build_data_delayed_alerts,
    build_data_missing_alerts,
    build_duplicate_upload_alerts,
    build_revenue_spike_alerts,
    build_settlement_diff_alerts,
)
from src.config import settings
from src.models import AlertLog, DailyRevenue, ReconciliationResult, StoreMaster, ValidationResult


@dataclass(frozen=True)
class AlertSummary:
    """阶段 6 运行结果摘要。"""

    total_alerts: int
    data_missing: int
    data_delayed: int
    duplicate_upload: int
    revenue_spike: int
    settlement_diff: int
    bank_auth_invalid: int


def _load_store_dim_df(session: Session) -> pd.DataFrame:
    stmt = select(StoreMaster.store_id, StoreMaster.partner_id, StoreMaster.brand_name)
    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["store_id", "partner_id", "brand_name"])


def _load_revenue_df(session: Session) -> pd.DataFrame:
    stmt = select(DailyRevenue.date, DailyRevenue.store_id, DailyRevenue.net_revenue, DailyRevenue.upload_time)
    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["date", "store_id", "net_revenue", "upload_time"])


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
    return pd.DataFrame(rows, columns=["id", "batch_id", "date", "store_id", "validation_status", "error_reason"])


def _load_recon_df(session: Session) -> pd.DataFrame:
    stmt = select(
        ReconciliationResult.date,
        ReconciliationResult.store_id,
        ReconciliationResult.expected_share_amount,
        ReconciliationResult.actual_share_amount,
        ReconciliationResult.diff_amount,
        ReconciliationResult.recon_status,
        ReconciliationResult.recon_reason,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=[
            "date",
            "store_id",
            "expected_share_amount",
            "actual_share_amount",
            "diff_amount",
            "recon_status",
            "recon_reason",
        ],
    )


def _build_missing_scope_df(store_dim_df: pd.DataFrame, revenue_df: pd.DataFrame) -> pd.DataFrame:
    """
    以已有 revenue 日期范围 + 全量门店生成观察范围，识别缺失数据。
    """
    if revenue_df.empty or store_dim_df.empty:
        return pd.DataFrame(columns=["date", "store_id"])

    revenue_dates = sorted(pd.to_datetime(revenue_df["date"], errors="coerce").dropna().dt.date.unique().tolist())
    if not revenue_dates:
        return pd.DataFrame(columns=["date", "store_id"])

    all_pairs = pd.MultiIndex.from_product(
        [revenue_dates, store_dim_df["store_id"].tolist()],
        names=["date", "store_id"],
    ).to_frame(index=False)
    existing = revenue_df.copy()
    existing["date"] = pd.to_datetime(existing["date"], errors="coerce").dt.date
    existing = existing[["date", "store_id"]].drop_duplicates()
    missing = all_pairs.merge(existing, how="left", on=["date", "store_id"], indicator=True)
    missing = missing[missing["_merge"] == "left_only"][["date", "store_id"]]
    return missing


def _build_alert_id(row: pd.Series) -> str:
    """生成稳定的 alert_id。"""
    raw = f"{row['date']}|{row['store_id']}|{row['alert_type']}"
    digest = md5(raw.encode("utf-8")).hexdigest()[:16]
    return f"ALT_{digest}"


def _replace_alert_log_table(session: Session, alert_df: pd.DataFrame) -> None:
    """重建 alert_log，便于演示重复执行。"""
    session.execute(delete(AlertLog))
    if alert_df.empty:
        return

    records: List[AlertLog] = []
    for _, row in alert_df.iterrows():
        records.append(
            AlertLog(
                alert_id=str(row["alert_id"]),
                date=row["date"] if pd.notna(row["date"]) else date.today(),
                store_id=str(row["store_id"]),
                partner_id=str(row["partner_id"]),
                brand_name=str(row["brand_name"]),
                alert_type=str(row["alert_type"]),
                severity=str(row["severity"]),
                description=str(row["description"]),
                suggested_action=str(row["suggested_action"]),
                status=str(row["status"]),
            )
        )
    session.add_all(records)


def run_alert_generation(
    session: Session,
    validation_batch_id: Optional[str] = None,
) -> Tuple[pd.DataFrame, AlertSummary]:
    """
    执行预警生成流程并写入 alert_log。
    """
    store_dim_df = _load_store_dim_df(session)
    revenue_df = _load_revenue_df(session)
    validation_df = _load_validation_df(session, batch_id=validation_batch_id)
    recon_df = _load_recon_df(session)

    # 去重验收结果，避免同一 store-date 多条重复告警
    if not validation_df.empty:
        validation_df = validation_df.sort_values("id").drop_duplicates(subset=["date", "store_id"], keep="last")

    missing_scope_df = _build_missing_scope_df(store_dim_df=store_dim_df, revenue_df=revenue_df)
    alert_frames = [
        build_data_missing_alerts(missing_scope_df, store_dim_df=store_dim_df),
        build_data_delayed_alerts(validation_df, store_dim_df=store_dim_df),
        build_duplicate_upload_alerts(validation_df, store_dim_df=store_dim_df),
        build_revenue_spike_alerts(
            revenue_df=revenue_df.drop_duplicates(subset=["date", "store_id"], keep="last"),
            store_dim_df=store_dim_df,
            config=AlertConfig(revenue_spike_threshold=settings.revenue_spike_threshold),
        ),
        build_settlement_diff_alerts(recon_df=recon_df, store_dim_df=store_dim_df),
        build_bank_auth_invalid_alerts(recon_df=recon_df, store_dim_df=store_dim_df),
    ]

    non_empty = [df for df in alert_frames if not df.empty]
    if non_empty:
        alert_df = pd.concat(non_empty, ignore_index=True)
        alert_df["date"] = pd.to_datetime(alert_df["date"], errors="coerce").dt.date
        alert_df = alert_df.drop_duplicates(subset=["date", "store_id", "alert_type"], keep="first")
        alert_df["alert_id"] = alert_df.apply(_build_alert_id, axis=1)
    else:
        alert_df = pd.DataFrame(
            columns=[
                "alert_id",
                "date",
                "store_id",
                "partner_id",
                "brand_name",
                "alert_type",
                "severity",
                "description",
                "suggested_action",
                "status",
            ]
        )

    _replace_alert_log_table(session, alert_df)

    summary = AlertSummary(
        total_alerts=len(alert_df),
        data_missing=int((alert_df["alert_type"] == "DATA_MISSING").sum()) if not alert_df.empty else 0,
        data_delayed=int((alert_df["alert_type"] == "DATA_DELAYED").sum()) if not alert_df.empty else 0,
        duplicate_upload=int((alert_df["alert_type"] == "DUPLICATE_UPLOAD").sum()) if not alert_df.empty else 0,
        revenue_spike=int((alert_df["alert_type"] == "REVENUE_SPIKE").sum()) if not alert_df.empty else 0,
        settlement_diff=int((alert_df["alert_type"] == "SETTLEMENT_DIFF").sum()) if not alert_df.empty else 0,
        bank_auth_invalid=int((alert_df["alert_type"] == "BANK_AUTH_INVALID").sum()) if not alert_df.empty else 0,
    )
    return alert_df, summary

