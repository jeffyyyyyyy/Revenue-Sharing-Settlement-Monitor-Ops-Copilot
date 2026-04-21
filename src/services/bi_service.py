"""
BI 数据服务编排。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.bi_export import build_all_bi_tables
from src.config import settings
from src.models import AlertLog, DailyRevenue, ReconciliationResult, StoreMaster, ValidationResult


@dataclass(frozen=True)
class BIExportSummary:
    """阶段 7 导出摘要。"""

    output_dir: str
    bi_kpi_daily_rows: int
    bi_alert_summary_rows: int
    bi_partner_quality_rows: int
    bi_region_summary_rows: int
    bi_store_exception_detail_rows: int


def _read_revenue_df(session: Session) -> pd.DataFrame:
    stmt = select(DailyRevenue.date, DailyRevenue.store_id, DailyRevenue.net_revenue)
    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["date", "store_id", "net_revenue"])


def _read_validation_df(session: Session, batch_id: Optional[str] = None) -> pd.DataFrame:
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
    df = pd.DataFrame(rows, columns=["id", "batch_id", "date", "store_id", "validation_status", "error_reason"])
    if not df.empty:
        df = df.sort_values("id").drop_duplicates(subset=["date", "store_id"], keep="last")
    return df


def _read_recon_df(session: Session) -> pd.DataFrame:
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


def _read_alert_df(session: Session) -> pd.DataFrame:
    stmt = select(
        AlertLog.alert_id,
        AlertLog.date,
        AlertLog.store_id,
        AlertLog.partner_id,
        AlertLog.brand_name,
        AlertLog.alert_type,
        AlertLog.severity,
        AlertLog.description,
        AlertLog.status,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=[
            "alert_id",
            "date",
            "store_id",
            "partner_id",
            "brand_name",
            "alert_type",
            "severity",
            "description",
            "status",
        ],
    )


def _read_store_df(session: Session) -> pd.DataFrame:
    stmt = select(
        StoreMaster.store_id,
        StoreMaster.store_name,
        StoreMaster.brand_name,
        StoreMaster.partner_id,
        StoreMaster.region,
        StoreMaster.city,
    )
    rows = session.execute(stmt).all()
    return pd.DataFrame(rows, columns=["store_id", "store_name", "brand_name", "partner_id", "region", "city"])


def export_bi_tables_to_csv(
    session: Session,
    validation_batch_id: Optional[str] = None,
    output_dir: Optional[str] = None,
) -> tuple[Dict[str, pd.DataFrame], BIExportSummary]:
    """
    构建并导出 BI 主题表到 CSV。
    """
    out_dir = Path(output_dir) if output_dir else settings.export_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    revenue_df = _read_revenue_df(session)
    validation_df = _read_validation_df(session, batch_id=validation_batch_id)
    recon_df = _read_recon_df(session)
    alert_df = _read_alert_df(session)
    store_df = _read_store_df(session)

    tables = build_all_bi_tables(
        revenue_df=revenue_df,
        validation_df=validation_df,
        recon_df=recon_df,
        alert_df=alert_df,
        store_df=store_df,
    )

    for table_name, df in tables.items():
        csv_path = out_dir / f"{table_name}.csv"
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    summary = BIExportSummary(
        output_dir=str(out_dir),
        bi_kpi_daily_rows=len(tables["bi_kpi_daily"]),
        bi_alert_summary_rows=len(tables["bi_alert_summary"]),
        bi_partner_quality_rows=len(tables["bi_partner_quality"]),
        bi_region_summary_rows=len(tables["bi_region_summary"]),
        bi_store_exception_detail_rows=len(tables["bi_store_exception_detail"]),
    )
    return tables, summary

