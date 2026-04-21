"""
对账结果页面。
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import select

from src.db import get_db_session
from src.models import ReconciliationResult


def _load_recon_df() -> pd.DataFrame:
    """读取对账结果。"""
    with get_db_session() as session:
        rows = session.execute(
            select(
                ReconciliationResult.date,
                ReconciliationResult.store_id,
                ReconciliationResult.expected_share_amount,
                ReconciliationResult.actual_share_amount,
                ReconciliationResult.diff_amount,
                ReconciliationResult.recon_status,
                ReconciliationResult.recon_reason,
            )
        ).all()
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


def render_reconciliation_page() -> None:
    """渲染对账页面。"""
    st.subheader("对账结果")
    recon_df = _load_recon_df()
    if recon_df.empty:
        st.info("暂无对账结果，请先在“分成计算”页面执行流程。")
        return

    recon_df["expected_share_amount"] = pd.to_numeric(recon_df["expected_share_amount"], errors="coerce").fillna(0.0)
    recon_df["actual_share_amount"] = pd.to_numeric(recon_df["actual_share_amount"], errors="coerce").fillna(0.0)
    recon_df["diff_amount"] = pd.to_numeric(recon_df["diff_amount"], errors="coerce").fillna(0.0)
    recon_df["date"] = pd.to_datetime(recon_df["date"], errors="coerce")

    col1, col2, col3 = st.columns(3)
    col1.metric("应分总金额", f"{recon_df['expected_share_amount'].sum():,.2f}")
    col2.metric("实分总金额", f"{recon_df['actual_share_amount'].sum():,.2f}")
    col3.metric("异常笔数", int((recon_df["recon_status"] == "EXCEPTION").sum()))

    status_df = recon_df.groupby("recon_status", as_index=False).size()
    fig_status = px.bar(status_df, x="recon_status", y="size", title="对账状态分布")
    st.plotly_chart(fig_status, use_container_width=True)

    trend_df = recon_df.groupby("date", as_index=False).agg(diff_amount=("diff_amount", "sum"))
    fig_trend = px.line(trend_df, x="date", y="diff_amount", title="差异金额日趋势")
    st.plotly_chart(fig_trend, use_container_width=True)

    st.markdown("#### 对账明细")
    st.dataframe(recon_df.sort_values(["date", "store_id"]), use_container_width=True, hide_index=True)

