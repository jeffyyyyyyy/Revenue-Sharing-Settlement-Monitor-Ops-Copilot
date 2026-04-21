"""
对账核心规则模块。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass(frozen=True)
class ReconciliationConfig:
    """对账参数。"""

    diff_threshold: float = 50.0


def _to_numeric(series: pd.Series) -> pd.Series:
    """安全转换为数值。"""
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def build_reconciliation_df(
    calc_df: pd.DataFrame,
    actual_df: pd.DataFrame,
    config: Optional[ReconciliationConfig] = None,
) -> pd.DataFrame:
    """
    构建对账结果 DataFrame。

    识别问题：
    1) 应分正常但实分为 0
    2) 差异超过阈值
    3) 银行授权失效导致失败
    """
    config = config or ReconciliationConfig()

    calc_work = calc_df.copy()
    actual_work = actual_df.copy()

    if calc_work.empty and actual_work.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "store_id",
                "expected_share_amount",
                "actual_share_amount",
                "diff_amount",
                "recon_status",
                "recon_reason",
            ]
        )

    if not calc_work.empty:
        calc_work["date"] = pd.to_datetime(calc_work["date"], errors="coerce").dt.date
        calc_work["expected_share_amount"] = _to_numeric(calc_work["expected_share_amount"])
        calc_work = calc_work[["date", "store_id", "expected_share_amount", "calc_status", "calc_reason"]]
    else:
        calc_work = pd.DataFrame(columns=["date", "store_id", "expected_share_amount", "calc_status", "calc_reason"])

    if not actual_work.empty:
        actual_work["date"] = pd.to_datetime(actual_work["date"], errors="coerce").dt.date
        actual_work["actual_share_amount"] = _to_numeric(actual_work["actual_share_amount"])
        actual_work = actual_work[
            [
                "date",
                "store_id",
                "actual_share_amount",
                "settlement_status",
                "bank_auth_status",
            ]
        ]
    else:
        actual_work = pd.DataFrame(columns=["date", "store_id", "actual_share_amount", "settlement_status", "bank_auth_status"])

    merged = calc_work.merge(actual_work, how="outer", on=["date", "store_id"])
    merged["expected_share_amount"] = _to_numeric(merged["expected_share_amount"])
    merged["actual_share_amount"] = _to_numeric(merged["actual_share_amount"])
    merged["diff_amount"] = (merged["actual_share_amount"] - merged["expected_share_amount"]).round(2)

    recon_status = []
    recon_reason = []

    for _, row in merged.iterrows():
        expected = float(row["expected_share_amount"])
        actual = float(row["actual_share_amount"])
        diff = float(row["diff_amount"])
        calc_status = str(row.get("calc_status", "") or "")
        bank_auth_status = str(row.get("bank_auth_status", "") or "")

        if calc_status == "FAILED":
            recon_status.append("EXCEPTION")
            recon_reason.append("CALCULATION_FAILED")
            continue

        if bank_auth_status == "INVALID":
            recon_status.append("EXCEPTION")
            recon_reason.append("BANK_AUTH_INVALID")
            continue

        if expected > 0 and actual == 0:
            recon_status.append("EXCEPTION")
            recon_reason.append("EXPECTED_NONZERO_ACTUAL_ZERO")
            continue

        if abs(diff) > config.diff_threshold:
            recon_status.append("EXCEPTION")
            recon_reason.append("DIFF_OVER_THRESHOLD")
            continue

        if expected == 0 and actual == 0:
            recon_status.append("MATCHED")
            recon_reason.append("NO_SETTLEMENT_REQUIRED")
            continue

        recon_status.append("MATCHED")
        recon_reason.append("OK")

    merged["recon_status"] = recon_status
    merged["recon_reason"] = recon_reason

    return merged[
        [
            "date",
            "store_id",
            "expected_share_amount",
            "actual_share_amount",
            "diff_amount",
            "recon_status",
            "recon_reason",
        ]
    ].copy()

