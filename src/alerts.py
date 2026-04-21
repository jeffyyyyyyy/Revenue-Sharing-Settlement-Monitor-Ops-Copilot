"""
异常预警规则模块。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd


@dataclass(frozen=True)
class AlertConfig:
    """告警参数。"""

    revenue_spike_threshold: float = 0.5


def _severity_for_alert(alert_type: str) -> str:
    """根据异常类型给出默认严重等级。"""
    mapping = {
        "DATA_MISSING": "HIGH",
        "DATA_DELAYED": "MEDIUM",
        "DUPLICATE_UPLOAD": "MEDIUM",
        "REVENUE_SPIKE": "HIGH",
        "SETTLEMENT_DIFF": "HIGH",
        "BANK_AUTH_INVALID": "CRITICAL",
    }
    return mapping.get(alert_type, "MEDIUM")


def _suggested_action_for_alert(alert_type: str) -> str:
    """根据异常类型给出建议动作。"""
    mapping = {
        "DATA_MISSING": "联系合作方补传当日数据，并检查接口任务是否中断。",
        "DATA_DELAYED": "核查合作方上传时点，必要时调整催报SOP。",
        "DUPLICATE_UPLOAD": "确认批次幂等策略，保留最新有效数据并排查重传原因。",
        "REVENUE_SPIKE": "对比近7日经营波动，排查活动、闭店或数据口径变更。",
        "SETTLEMENT_DIFF": "复核分成比例、上下限规则及实分执行流水。",
        "BANK_AUTH_INVALID": "联系门店完成银行卡授权更新后重试扣款。",
    }
    return mapping.get(alert_type, "请按SOP排查并记录处理结果。")


def _build_alert_frame(
    base_df: pd.DataFrame,
    alert_type: str,
    description_col: str,
) -> pd.DataFrame:
    """统一补齐告警标准字段。"""
    if base_df.empty:
        return pd.DataFrame(
            columns=[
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

    out = base_df.copy()
    out["alert_type"] = alert_type
    out["severity"] = _severity_for_alert(alert_type)
    out["description"] = out[description_col]
    out["suggested_action"] = _suggested_action_for_alert(alert_type)
    out["status"] = "OPEN"
    return out[
        [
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
    ]


def build_data_missing_alerts(
    missing_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
) -> pd.DataFrame:
    """构建数据缺失告警。"""
    if missing_df.empty:
        return pd.DataFrame()

    work = missing_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    joined = work.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = "当日经营数据缺失，未收到有效上传记录。"
    return _build_alert_frame(joined, "DATA_MISSING", "description_msg")


def build_data_delayed_alerts(
    validation_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
) -> pd.DataFrame:
    """构建上传延迟告警。"""
    if validation_df.empty:
        return pd.DataFrame()

    work = validation_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    delayed = work[work["error_reason"].fillna("").str.contains("UPLOAD_DELAYED", regex=False)]
    if delayed.empty:
        return pd.DataFrame()

    delayed = delayed[["date", "store_id"]].drop_duplicates()
    joined = delayed.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = "数据上传超过时效阈值，影响清结算时效。"
    return _build_alert_frame(joined, "DATA_DELAYED", "description_msg")


def build_duplicate_upload_alerts(
    validation_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
) -> pd.DataFrame:
    """构建重复上传告警。"""
    if validation_df.empty:
        return pd.DataFrame()

    work = validation_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    dup = work[
        work["error_reason"]
        .fillna("")
        .str.contains("DUPLICATE_IN_BATCH|DUPLICATE_IN_DATABASE", regex=True)
    ]
    if dup.empty:
        return pd.DataFrame()

    dup = dup[["date", "store_id"]].drop_duplicates()
    joined = dup.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = "发现同门店同日重复上传记录，存在重复入账风险。"
    return _build_alert_frame(joined, "DUPLICATE_UPLOAD", "description_msg")


def build_revenue_spike_alerts(
    revenue_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
    config: Optional[AlertConfig] = None,
) -> pd.DataFrame:
    """构建收入波动告警（相对过去7日均值偏离阈值）。"""
    config = config or AlertConfig()
    if revenue_df.empty:
        return pd.DataFrame()

    work = revenue_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    work["net_revenue"] = pd.to_numeric(work["net_revenue"], errors="coerce").fillna(0.0)
    work = work.sort_values(["store_id", "date"])
    work["rolling_7d_avg"] = (
        work.groupby("store_id")["net_revenue"]
        .transform(lambda s: s.shift(1).rolling(window=7, min_periods=3).mean())
    )
    work["deviation_ratio"] = (
        (work["net_revenue"] - work["rolling_7d_avg"]).abs() / work["rolling_7d_avg"]
    )
    spike = work[
        work["rolling_7d_avg"].notna()
        & (work["rolling_7d_avg"] > 0)
        & (work["deviation_ratio"] > config.revenue_spike_threshold)
    ][["date", "store_id", "net_revenue", "rolling_7d_avg", "deviation_ratio"]]
    if spike.empty:
        return pd.DataFrame()

    joined = spike.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = joined.apply(
        lambda x: (
            f"净收入异常波动，较近7日均值偏离{round(float(x['deviation_ratio']) * 100, 1)}%，"
            f"当日{round(float(x['net_revenue']), 2)}，近7日均值{round(float(x['rolling_7d_avg']), 2)}。"
        ),
        axis=1,
    )
    return _build_alert_frame(joined, "REVENUE_SPIKE", "description_msg")


def build_settlement_diff_alerts(
    recon_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
) -> pd.DataFrame:
    """构建分成差异告警。"""
    if recon_df.empty:
        return pd.DataFrame()

    work = recon_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    work["expected_share_amount"] = pd.to_numeric(work["expected_share_amount"], errors="coerce").fillna(0.0)
    work["actual_share_amount"] = pd.to_numeric(work["actual_share_amount"], errors="coerce").fillna(0.0)
    work["diff_amount"] = pd.to_numeric(work["diff_amount"], errors="coerce").fillna(0.0)

    diff = work[
        work["recon_reason"].isin(["DIFF_OVER_THRESHOLD", "EXPECTED_NONZERO_ACTUAL_ZERO"])
    ]
    if diff.empty:
        return pd.DataFrame()

    joined = diff.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = joined.apply(
        lambda x: (
            f"分成对账异常：应分{round(float(x['expected_share_amount']), 2)}，"
            f"实分{round(float(x['actual_share_amount']), 2)}，差异{round(float(x['diff_amount']), 2)}。"
        ),
        axis=1,
    )
    return _build_alert_frame(joined, "SETTLEMENT_DIFF", "description_msg")


def build_bank_auth_invalid_alerts(
    recon_df: pd.DataFrame,
    store_dim_df: pd.DataFrame,
) -> pd.DataFrame:
    """构建银行授权异常告警。"""
    if recon_df.empty:
        return pd.DataFrame()

    work = recon_df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce").dt.date
    invalid = work[work["recon_reason"] == "BANK_AUTH_INVALID"][["date", "store_id"]]
    if invalid.empty:
        return pd.DataFrame()

    joined = invalid.merge(store_dim_df, how="left", on="store_id")
    joined["description_msg"] = "银行授权失效导致结算失败，需先完成授权补录。"
    return _build_alert_frame(joined, "BANK_AUTH_INVALID", "description_msg")

