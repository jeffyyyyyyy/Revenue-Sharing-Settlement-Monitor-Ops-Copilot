"""
运营 Copilot（阶段 8）。

能力：
1. 当日异常总结
2. 按异常类型给排查建议
3. SOP 问答
4. 若配置 API_KEY + BASE_URL，可调用外部 OpenAI 兼容接口
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
from typing import Dict, Optional

import pandas as pd
from openai import OpenAI
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.config import settings
from src.models import AlertLog


ALERT_TYPE_CN_MAP = {
    "DATA_MISSING": "数据缺失",
    "DATA_DELAYED": "数据延迟",
    "DUPLICATE_UPLOAD": "重复上传",
    "REVENUE_SPIKE": "收入波动异常",
    "SETTLEMENT_DIFF": "分成差异异常",
    "BANK_AUTH_INVALID": "银行授权异常",
}

ALERT_SUGGESTION_MAP = {
    "DATA_MISSING": "先确认合作方接口是否按时推送，再执行缺失门店补传。",
    "DATA_DELAYED": "检查上传时点和批处理窗口，必要时升级催报并复盘时效 SLA。",
    "DUPLICATE_UPLOAD": "核查重传触发原因，保留最新批次并确认幂等去重策略生效。",
    "REVENUE_SPIKE": "对比近 7 日均值与活动计划，确认是否促销/闭店/口径变化导致。",
    "SETTLEMENT_DIFF": "复核合同比例、封顶封底与实分执行流水，定位差异来源。",
    "BANK_AUTH_INVALID": "联系门店重新授权并回补失败扣款，跟踪授权完成率。",
}


@dataclass(frozen=True)
class AssistantResponse:
    """AI 助手响应结构。"""

    mode: str
    answer: str
    used_date: Optional[date]


def _load_alert_df(session: Session, target_date: Optional[date] = None) -> pd.DataFrame:
    """读取告警数据。"""
    stmt = select(
        AlertLog.date,
        AlertLog.store_id,
        AlertLog.partner_id,
        AlertLog.brand_name,
        AlertLog.alert_type,
        AlertLog.severity,
        AlertLog.description,
        AlertLog.status,
    )
    if target_date:
        stmt = stmt.where(AlertLog.date == target_date)
    rows = session.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=[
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


def _parse_date_from_text(question: str) -> Optional[date]:
    """从用户问题中提取日期（支持 YYYY-MM-DD / YYYY/MM/DD）。"""
    match = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", question)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _latest_date_in_alerts(session: Session) -> Optional[date]:
    """获取告警表中的最新日期。"""
    df = _load_alert_df(session=session, target_date=None)
    if df.empty:
        return None
    return pd.to_datetime(df["date"], errors="coerce").dt.date.max()


def _build_daily_summary(alert_df: pd.DataFrame, target_date: Optional[date]) -> str:
    """生成当日异常总结。"""
    if alert_df.empty:
        date_txt = target_date.isoformat() if target_date else "目标日期"
        return f"{date_txt} 暂无异常告警，整体运行平稳。"

    work = alert_df.copy()
    total = len(work)
    store_count = work["store_id"].nunique()
    partner_count = work["partner_id"].nunique()
    type_stats = (
        work.groupby("alert_type", as_index=False)
        .size()
        .sort_values("size", ascending=False)
        .head(3)
    )
    type_lines = [
        f"- {ALERT_TYPE_CN_MAP.get(r['alert_type'], r['alert_type'])}: {int(r['size'])} 条"
        for _, r in type_stats.iterrows()
    ]
    top_type = type_stats.iloc[0]["alert_type"] if not type_stats.empty else None
    top_type_cn = ALERT_TYPE_CN_MAP.get(top_type, str(top_type)) if top_type else "未知"

    date_txt = target_date.isoformat() if target_date else str(pd.to_datetime(work["date"]).dt.date.max())
    summary = [
        f"{date_txt} 异常总计 {total} 条，涉及门店 {store_count} 家、合作方 {partner_count} 个。",
        "主要异常类型：",
        *type_lines,
        f"建议优先处理：{top_type_cn}。",
    ]
    return "\n".join(summary)


def _build_type_suggestion(question: str) -> Optional[str]:
    """按问题关键词匹配异常类型并给建议。"""
    keyword_map = {
        "数据缺失": "DATA_MISSING",
        "缺失": "DATA_MISSING",
        "延迟": "DATA_DELAYED",
        "重复": "DUPLICATE_UPLOAD",
        "波动": "REVENUE_SPIKE",
        "收入异常": "REVENUE_SPIKE",
        "分成差异": "SETTLEMENT_DIFF",
        "差异": "SETTLEMENT_DIFF",
        "授权": "BANK_AUTH_INVALID",
        "银行": "BANK_AUTH_INVALID",
    }
    q = question.lower()
    for k, alert_type in keyword_map.items():
        if k in question or k.lower() in q:
            return f"{ALERT_TYPE_CN_MAP.get(alert_type, alert_type)}排查建议：{ALERT_SUGGESTION_MAP[alert_type]}"
    return None


def _load_sop_text() -> str:
    """读取 SOP 文档。"""
    sop_path = Path(settings.docs_dir) / "sop_docs.md"
    if not sop_path.exists():
        return ""
    return sop_path.read_text(encoding="utf-8")


def _sop_fallback_answer(question: str, sop_text: str) -> str:
    """基于本地关键词的 SOP 问答。"""
    rules: Dict[str, str] = {
        "数据验收": "数据验收优先检查必填、门店存在性、金额关系、日期合法、重复和时效。",
        "银行授权": "银行授权异常先做授权状态核查，再触达门店完成授权并执行失败重试。",
        "分成差异": "分成差异排查路径：合同规则 -> 应分计算 -> 实分流水 -> 银行状态。",
        "上传延迟": "上传延迟先看合作方批次时点，再排查接口延迟和任务调度拥堵。",
        "重复上传": "重复上传需确认重传原因，保留最新批次并检查幂等机制。",
    }
    for k, v in rules.items():
        if k in question:
            return v

    if sop_text:
        lines = [line.strip() for line in sop_text.splitlines() if line.strip()]
        preview = "；".join(lines[:3])
        return f"未命中明确规则，给你 SOP 摘要：{preview}"
    return "当前未找到可匹配的 SOP 规则，请换一种问法或先完善 docs/sop_docs.md。"


def _should_use_external_llm() -> bool:
    """判断是否启用外部 LLM。"""
    return bool(settings.api_key and settings.base_url)


def _call_external_llm(prompt: str, context_text: str) -> str:
    """调用 OpenAI 兼容接口。"""
    client = OpenAI(
        api_key=settings.api_key,
        base_url=settings.base_url,
    )
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": (
                    "你是清结算运营 Copilot，请基于上下文给出简洁、可执行的运营建议。"
                    "输出使用中文，先给结论，再给排查步骤。"
                ),
            },
            {
                "role": "user",
                "content": f"问题：{prompt}\n\n上下文：\n{context_text}",
            },
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content or "模型未返回内容。"


def answer_ops_question(
    session: Session,
    question: str,
    target_date: Optional[date] = None,
) -> AssistantResponse:
    """
    运营 Copilot 主入口。

    路由策略：
    - 若启用外部 LLM：基于当日告警摘要 + SOP 上下文回答
    - 否则：本地 fallback（异常总结 / 类型建议 / SOP 问答）
    """
    parsed_date = target_date or _parse_date_from_text(question) or _latest_date_in_alerts(session)
    alert_df = _load_alert_df(session=session, target_date=parsed_date) if parsed_date else pd.DataFrame()
    sop_text = _load_sop_text()

    # 外部 LLM 模式
    if _should_use_external_llm():
        context = _build_daily_summary(alert_df=alert_df, target_date=parsed_date)
        if sop_text:
            context = f"{context}\n\nSOP 摘要：\n{sop_text[:2000]}"
        answer = _call_external_llm(prompt=question, context_text=context)
        return AssistantResponse(mode="llm", answer=answer, used_date=parsed_date)

    # 本地 fallback：先看是否是“总结类”问题
    summary_keywords = ["总结", "异常", "为什么", "上升", "最多", "今日", "今天"]
    if any(k in question for k in summary_keywords):
        summary = _build_daily_summary(alert_df=alert_df, target_date=parsed_date)
        return AssistantResponse(mode="fallback", answer=summary, used_date=parsed_date)

    # 再看是否是“类型建议类”问题
    type_advice = _build_type_suggestion(question)
    if type_advice:
        return AssistantResponse(mode="fallback", answer=type_advice, used_date=parsed_date)

    # 最后走 SOP 问答
    sop_answer = _sop_fallback_answer(question=question, sop_text=sop_text)
    return AssistantResponse(mode="fallback", answer=sop_answer, used_date=parsed_date)


def demo_answer(session: Session) -> str:
    """提供一个演示问答样例。"""
    sample_question = "今天为什么异常门店数上升？"
    res = answer_ops_question(session=session, question=sample_question, target_date=None)
    return f"[{res.mode}] {res.answer}"

