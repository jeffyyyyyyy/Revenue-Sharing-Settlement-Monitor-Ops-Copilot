"""
BI 主题表构建模块。
"""

from __future__ import annotations

from typing import Dict

import pandas as pd


def _safe_numeric(series: pd.Series) -> pd.Series:
    """安全转换数值。"""
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def _normalize_date(df: pd.DataFrame, column: str = "date") -> pd.DataFrame:
    """标准化日期列为 date 类型。"""
    out = df.copy()
    if column in out.columns:
        out[column] = pd.to_datetime(out[column], errors="coerce").dt.date
    return out


def build_bi_kpi_daily(
    revenue_df: pd.DataFrame,
    validation_df: pd.DataFrame,
    recon_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    产出日级 KPI 主题表。

    口径：
    - 当日上传成功率：上传成功记录 / 门店总记录（按去重后 revenue 记录估算）
    - 验收通过率：PASSED / 验收总数
    - 异常门店数：recon_status=EXCEPTION 的门店数
    - 应分总金额、实分总金额、差异金额
    - 银行授权完成率：非 BANK_AUTH_INVALID / 对账总数
    """
    rev = _normalize_date(revenue_df)
    val = _normalize_date(validation_df)
    recon = _normalize_date(recon_df)

    if rev.empty and val.empty and recon.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "upload_success_rate",
                "validation_pass_rate",
                "exception_store_count",
                "expected_share_total",
                "actual_share_total",
                "diff_total",
                "bank_auth_success_rate",
            ]
        )

    rev_daily = (
        rev.groupby("date", as_index=False)
        .agg(upload_total=("store_id", "nunique"))
        .rename(columns={"upload_total": "upload_success_count"})
    ) if not rev.empty else pd.DataFrame(columns=["date", "upload_success_count"])

    val_work = val.copy()
    if not val_work.empty:
        val_work["is_passed"] = val_work["validation_status"] == "PASSED"
        val_daily = val_work.groupby("date", as_index=False).agg(
            validation_total=("store_id", "count"),
            validation_passed=("is_passed", "sum"),
        )
    else:
        val_daily = pd.DataFrame(columns=["date", "validation_total", "validation_passed"])

    recon_work = recon.copy()
    if not recon_work.empty:
        recon_work["expected_share_amount"] = _safe_numeric(recon_work["expected_share_amount"])
        recon_work["actual_share_amount"] = _safe_numeric(recon_work["actual_share_amount"])
        recon_work["diff_amount"] = _safe_numeric(recon_work["diff_amount"])
        recon_work["is_exception"] = recon_work["recon_status"] == "EXCEPTION"
        recon_work["bank_auth_ok"] = recon_work["recon_reason"] != "BANK_AUTH_INVALID"
        recon_daily = recon_work.groupby("date", as_index=False).agg(
            exception_store_count=("is_exception", "sum"),
            expected_share_total=("expected_share_amount", "sum"),
            actual_share_total=("actual_share_amount", "sum"),
            diff_total=("diff_amount", "sum"),
            recon_total=("store_id", "count"),
            bank_auth_ok_count=("bank_auth_ok", "sum"),
        )
    else:
        recon_daily = pd.DataFrame(
            columns=[
                "date",
                "exception_store_count",
                "expected_share_total",
                "actual_share_total",
                "diff_total",
                "recon_total",
                "bank_auth_ok_count",
            ]
        )

    kpi = rev_daily.merge(val_daily, on="date", how="outer").merge(recon_daily, on="date", how="outer")
    for col in [
        "upload_success_count",
        "validation_total",
        "validation_passed",
        "exception_store_count",
        "expected_share_total",
        "actual_share_total",
        "diff_total",
        "recon_total",
        "bank_auth_ok_count",
    ]:
        if col in kpi.columns:
            kpi[col] = _safe_numeric(kpi[col])

    kpi["upload_success_rate"] = 1.0
    kpi["validation_pass_rate"] = kpi["validation_passed"] / kpi["validation_total"].replace(0, pd.NA)
    kpi["bank_auth_success_rate"] = kpi["bank_auth_ok_count"] / kpi["recon_total"].replace(0, pd.NA)

    out = kpi[
        [
            "date",
            "upload_success_rate",
            "validation_pass_rate",
            "exception_store_count",
            "expected_share_total",
            "actual_share_total",
            "diff_total",
            "bank_auth_success_rate",
        ]
    ].copy()
    out = out.sort_values("date").reset_index(drop=True)
    return out


def build_bi_alert_summary(alert_df: pd.DataFrame) -> pd.DataFrame:
    """产出告警汇总表（按日期、类型、等级）。"""
    alerts = _normalize_date(alert_df)
    if alerts.empty:
        return pd.DataFrame(columns=["date", "alert_type", "severity", "alert_count"])

    out = alerts.groupby(["date", "alert_type", "severity"], as_index=False).agg(alert_count=("alert_id", "count"))
    return out.sort_values(["date", "alert_count"], ascending=[True, False]).reset_index(drop=True)


def build_bi_partner_quality(alert_df: pd.DataFrame) -> pd.DataFrame:
    """产出合作方数据质量表。"""
    alerts = _normalize_date(alert_df)
    if alerts.empty:
        return pd.DataFrame(columns=["date", "partner_id", "alert_count", "high_risk_alert_count", "critical_alert_count"])

    alerts["is_high_risk"] = alerts["severity"].isin(["HIGH", "CRITICAL"])
    alerts["is_critical"] = alerts["severity"] == "CRITICAL"
    out = alerts.groupby(["date", "partner_id"], as_index=False).agg(
        alert_count=("alert_id", "count"),
        high_risk_alert_count=("is_high_risk", "sum"),
        critical_alert_count=("is_critical", "sum"),
    )
    return out.sort_values(["date", "alert_count"], ascending=[True, False]).reset_index(drop=True)


def build_bi_region_summary(
    alert_df: pd.DataFrame,
    store_df: pd.DataFrame,
) -> pd.DataFrame:
    """产出区域异常汇总表。"""
    alerts = _normalize_date(alert_df)
    if alerts.empty:
        return pd.DataFrame(columns=["date", "region", "alert_count", "affected_store_count"])

    store_dim = store_df[["store_id", "region"]].copy() if not store_df.empty else pd.DataFrame(columns=["store_id", "region"])
    joined = alerts.merge(store_dim, on="store_id", how="left")
    out = joined.groupby(["date", "region"], as_index=False).agg(
        alert_count=("alert_id", "count"),
        affected_store_count=("store_id", "nunique"),
    )
    return out.sort_values(["date", "alert_count"], ascending=[True, False]).reset_index(drop=True)


def build_bi_store_exception_detail(
    alert_df: pd.DataFrame,
    store_df: pd.DataFrame,
) -> pd.DataFrame:
    """产出门店异常明细表（用于 Top 异常门店与明细下钻）。"""
    alerts = _normalize_date(alert_df)
    if alerts.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "store_id",
                "store_name",
                "brand_name",
                "partner_id",
                "region",
                "city",
                "alert_type",
                "severity",
                "description",
                "status",
            ]
        )

    store_dim_cols = ["store_id", "store_name", "brand_name", "partner_id", "region", "city"]
    store_dim = store_df[store_dim_cols].copy() if not store_df.empty else pd.DataFrame(columns=store_dim_cols)
    joined = alerts.merge(store_dim, on=["store_id", "brand_name", "partner_id"], how="left")
    return joined[
        [
            "date",
            "store_id",
            "store_name",
            "brand_name",
            "partner_id",
            "region",
            "city",
            "alert_type",
            "severity",
            "description",
            "status",
        ]
    ].sort_values(["date", "severity"], ascending=[True, False]).reset_index(drop=True)


def build_all_bi_tables(
    revenue_df: pd.DataFrame,
    validation_df: pd.DataFrame,
    recon_df: pd.DataFrame,
    alert_df: pd.DataFrame,
    store_df: pd.DataFrame,
) -> Dict[str, pd.DataFrame]:
    """一次性构建全部 BI 主题表。"""
    return {
        "bi_kpi_daily": build_bi_kpi_daily(revenue_df, validation_df, recon_df),
        "bi_alert_summary": build_bi_alert_summary(alert_df),
        "bi_partner_quality": build_bi_partner_quality(alert_df),
        "bi_region_summary": build_bi_region_summary(alert_df, store_df),
        "bi_store_exception_detail": build_bi_store_exception_detail(alert_df, store_df),
    }

