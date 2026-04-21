"""
分成计算核心规则模块。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd


@dataclass(frozen=True)
class SettlementConfig:
    """分成计算参数。"""

    min_amount_floor: float = 0.0


def deduplicate_daily_revenue(revenue_df: pd.DataFrame) -> pd.DataFrame:
    """
    按 `store_id + date` 去重，保留最新上传记录。

    重复上传时通常以较晚上传的版本作为有效记录。
    """
    if revenue_df.empty:
        return revenue_df.copy()

    work_df = revenue_df.copy()
    work_df["date"] = pd.to_datetime(work_df["date"], errors="coerce").dt.date
    work_df["upload_time"] = pd.to_datetime(work_df["upload_time"], errors="coerce")
    work_df.sort_values(by=["store_id", "date", "upload_time"], inplace=True)
    work_df = work_df.drop_duplicates(subset=["store_id", "date"], keep="last")
    work_df.reset_index(drop=True, inplace=True)
    return work_df


def _contract_valid_on_date(row: pd.Series) -> bool:
    """判断合同在指定日期是否有效。"""
    biz_date = row["date"]
    status = row.get("contract_status")
    start_date = row.get("contract_start_date")
    end_date = row.get("contract_end_date")
    if pd.isna(biz_date) or pd.isna(start_date) or pd.isna(end_date):
        return False
    if str(status) != "ACTIVE":
        return False
    return start_date <= biz_date <= end_date


def _calculate_row_expected_amount(row: pd.Series, config: SettlementConfig) -> tuple[float, str, str]:
    """
    计算单条应分金额并返回状态。

    Returns:
        (expected_share_amount, calc_status, calc_reason)
    """
    if not bool(row.get("is_validation_passed", False)):
        return 0.0, "FAILED", "VALIDATION_FAILED"

    if bool(row.get("contract_missing", False)):
        return 0.0, "FAILED", "NO_CONTRACT_RULE"

    if not bool(row.get("is_contract_valid", False)):
        return 0.0, "SKIPPED", "CONTRACT_INACTIVE_OR_EXPIRED"

    net_revenue = float(row.get("net_revenue", 0.0) or 0.0)
    if net_revenue <= 0:
        return 0.0, "SKIPPED", "NON_POSITIVE_NET_REVENUE"

    share_ratio = float(row.get("share_ratio", 0.0) or 0.0)
    min_share = max(float(row.get("min_share_amount", 0.0) or 0.0), config.min_amount_floor)
    max_share = float(row.get("max_share_amount", 99999999.0) or 99999999.0)

    expected = net_revenue * share_ratio
    expected = max(min_share, expected)
    expected = min(max_share, expected)
    expected = round(expected, 2)
    return expected, "SUCCESS", "OK"


def build_settlement_calc_df(
    revenue_df: pd.DataFrame,
    contract_df: pd.DataFrame,
    validation_df: Optional[pd.DataFrame] = None,
    config: Optional[SettlementConfig] = None,
) -> pd.DataFrame:
    """
    构建应分计算结果 DataFrame。

    计算逻辑：
    1. 合同失效 -> expected=0
    2. 净收入<=0 -> expected=0
    3. expected = net_revenue * share_ratio
    4. 应用 min/max 截断
    """
    config = config or SettlementConfig()
    if revenue_df.empty:
        return pd.DataFrame(columns=["date", "store_id", "expected_share_amount", "calc_status", "calc_reason"])

    dedup_revenue_df = deduplicate_daily_revenue(revenue_df)
    dedup_revenue_df["date"] = pd.to_datetime(dedup_revenue_df["date"], errors="coerce").dt.date
    dedup_revenue_df["net_revenue"] = pd.to_numeric(dedup_revenue_df["net_revenue"], errors="coerce").fillna(0.0)

    contract_work = contract_df.copy()
    if not contract_work.empty:
        contract_work["contract_start_date"] = pd.to_datetime(contract_work["contract_start_date"], errors="coerce").dt.date
        contract_work["contract_end_date"] = pd.to_datetime(contract_work["contract_end_date"], errors="coerce").dt.date

    merged_df = dedup_revenue_df.merge(contract_work, how="left", on="store_id", suffixes=("", "_contract"))
    merged_df["contract_missing"] = merged_df["share_ratio"].isna()
    merged_df["is_contract_valid"] = merged_df.apply(_contract_valid_on_date, axis=1)

    # 验收通过标记：默认都通过；若提供 validation_df，则按 PASSED 过滤
    merged_df["is_validation_passed"] = True
    if validation_df is not None and not validation_df.empty:
        val_work = validation_df.copy()
        val_work["date"] = pd.to_datetime(val_work["date"], errors="coerce").dt.date
        val_work = val_work.sort_values("row_index") if "row_index" in val_work.columns else val_work
        val_work = val_work.drop_duplicates(subset=["date", "store_id"], keep="last")
        val_work["is_validation_passed"] = val_work["validation_status"] == "PASSED"
        merged_df = merged_df.merge(
            val_work[["date", "store_id", "is_validation_passed"]],
            how="left",
            on=["date", "store_id"],
            suffixes=("", "_val"),
        )
        merged_df["is_validation_passed"] = merged_df["is_validation_passed_val"].fillna(False)
        merged_df.drop(columns=["is_validation_passed_val"], inplace=True)

    calc_values = merged_df.apply(lambda row: _calculate_row_expected_amount(row, config), axis=1)
    merged_df["expected_share_amount"] = [v[0] for v in calc_values]
    merged_df["calc_status"] = [v[1] for v in calc_values]
    merged_df["calc_reason"] = [v[2] for v in calc_values]

    return merged_df[["date", "store_id", "expected_share_amount", "calc_status", "calc_reason"]].copy()

