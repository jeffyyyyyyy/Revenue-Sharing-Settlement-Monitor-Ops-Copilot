"""
数据验收规则模块。

实现阶段 4 要求的 7 条核心校验，并输出统一错误原因。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable, List, Optional, Sequence, Set, Tuple

import pandas as pd


REQUIRED_FIELDS = [
    "date",
    "store_id",
    "gross_revenue",
    "refund_amount",
    "net_revenue",
    "upload_time",
]


@dataclass(frozen=True)
class ValidationConfig:
    """验收参数配置。"""

    upload_deadline_hour: int = 11
    net_revenue_tolerance: float = 0.01


def _safe_parse_datetime(value: object) -> Optional[datetime]:
    """安全解析时间字符串。"""
    if pd.isna(value):
        return None
    try:
        return pd.to_datetime(value).to_pydatetime()
    except Exception:
        return None


def _safe_parse_date(value: object) -> Optional[date]:
    """安全解析日期。"""
    dt = _safe_parse_datetime(value)
    return dt.date() if dt else None


def _is_delayed_upload(biz_date: date, upload_dt: datetime, deadline_hour: int) -> bool:
    """判断是否晚于截止时间上传。"""
    deadline_dt = datetime.combine(biz_date + timedelta(days=1), time(hour=deadline_hour))
    return upload_dt > deadline_dt


def _required_field_check(row: pd.Series) -> Optional[str]:
    """必填字段不能为空。"""
    for field in REQUIRED_FIELDS:
        if field not in row or pd.isna(row[field]) or str(row[field]).strip() == "":
            return f"MISSING_REQUIRED_FIELD:{field}"
    return None


def validate_daily_revenue_df(
    df: pd.DataFrame,
    valid_store_ids: Iterable[str],
    existing_date_store_pairs: Iterable[Tuple[date, str]] | None = None,
    config: ValidationConfig | None = None,
) -> pd.DataFrame:
    """
    验证 daily_revenue 数据并输出逐条结果。

    校验规则：
    1) 必填字段不能为空
    2) store_id 必须在主数据中存在
    3) gross_revenue >= refund_amount
    4) net_revenue = gross_revenue - refund_amount（允许微小浮点误差）
    5) date 合法
    6) 同一 store_id + date 不允许重复（含批内重复 + 库内已有）
    7) upload_time 超时视为延迟
    """
    config = config or ValidationConfig()
    valid_store_set: Set[str] = set(valid_store_ids)
    existing_pairs: Set[Tuple[date, str]] = set(existing_date_store_pairs or [])

    work_df = df.copy()
    work_df.reset_index(drop=True, inplace=True)
    results: List[dict] = []

    # 预先计算批内重复 (store_id, date)
    parsed_dates = work_df["date"].apply(_safe_parse_date) if "date" in work_df.columns else pd.Series([None] * len(work_df))
    parsed_store_ids = work_df["store_id"].astype(str) if "store_id" in work_df.columns else pd.Series([""] * len(work_df))
    pair_series = list(zip(parsed_dates.tolist(), parsed_store_ids.tolist()))

    pair_count: dict = {}
    for pair in pair_series:
        pair_count[pair] = pair_count.get(pair, 0) + 1

    for idx, row in work_df.iterrows():
        error_reasons: List[str] = []

        # 规则 1: 必填
        missing_msg = _required_field_check(row)
        if missing_msg:
            error_reasons.append(missing_msg)
            results.append(
                {
                    "row_index": idx,
                    "date": None,
                    "store_id": str(row.get("store_id", "")),
                    "validation_status": "FAILED",
                    "error_reason": "|".join(error_reasons),
                    "is_delayed": False,
                }
            )
            continue

        # 规则 5: 日期合法
        biz_date = _safe_parse_date(row["date"])
        if not biz_date:
            error_reasons.append("INVALID_DATE")

        store_id = str(row["store_id"])

        # 规则 2: 门店存在
        if store_id not in valid_store_set:
            error_reasons.append("STORE_NOT_FOUND")

        # 规则 3: gross >= refund
        try:
            gross = float(row["gross_revenue"])
            refund = float(row["refund_amount"])
            net = float(row["net_revenue"])
            if gross < refund:
                error_reasons.append("GROSS_LT_REFUND")
        except Exception:
            error_reasons.append("INVALID_NUMERIC_FIELD")
            gross, refund, net = 0.0, 0.0, 0.0

        # 规则 4: net = gross - refund
        if abs((gross - refund) - net) > config.net_revenue_tolerance:
            error_reasons.append("NET_REVENUE_MISMATCH")

        # 规则 6: 重复（批内 + 库内）
        if biz_date:
            pair = (biz_date, store_id)
            if pair_count.get((biz_date, store_id), 0) > 1:
                error_reasons.append("DUPLICATE_IN_BATCH")
            if pair in existing_pairs:
                error_reasons.append("DUPLICATE_IN_DATABASE")

        # 规则 7: 上传延迟（只做标记，不直接判失败）
        is_delayed = False
        upload_dt = _safe_parse_datetime(row["upload_time"])
        if biz_date and upload_dt:
            is_delayed = _is_delayed_upload(biz_date, upload_dt, config.upload_deadline_hour)
            if is_delayed:
                error_reasons.append("UPLOAD_DELAYED")
        elif not upload_dt:
            error_reasons.append("INVALID_UPLOAD_TIME")

        validation_status = "FAILED"
        # UPLOAD_DELAYED 视为验收通过但有质量风险
        hard_fail_reasons = [x for x in error_reasons if x != "UPLOAD_DELAYED"]
        if len(hard_fail_reasons) == 0:
            validation_status = "PASSED"

        results.append(
            {
                "row_index": idx,
                "date": biz_date,
                "store_id": store_id,
                "validation_status": validation_status,
                "error_reason": "|".join(error_reasons),
                "is_delayed": is_delayed,
            }
        )

    return pd.DataFrame(results)

