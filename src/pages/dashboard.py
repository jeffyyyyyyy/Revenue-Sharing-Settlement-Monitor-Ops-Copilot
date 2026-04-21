"""
Dashboard 总览页。
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import select

from src.db import get_db_session
from src.models import AlertLog, ReconciliationResult, ValidationResult


def _load_dashboard_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取页面所需数据。"""
    with get_db_session() as session:
        val_rows = session.execute(
            select(
                ValidationResult.date,
                ValidationResult.store_id,
                ValidationResult.validation_status,
                ValidationResult.error_reason,
            )
        ).all()
        recon_rows = session.execute(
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
        alert_rows = session.execute(
            select(
                AlertLog.date,
                AlertLog.store_id,
                AlertLog.alert_type,
                AlertLog.severity,
            )
        ).all()

    val_df = pd.DataFrame(val_rows, columns=["date", "store_id", "validation_status", "error_reason"])
    recon_df = pd.DataFrame(
        recon_rows,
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
    alert_df = pd.DataFrame(alert_rows, columns=["date", "store_id", "alert_type", "severity"])
    return val_df, recon_df, alert_df


def render_dashboard_page() -> None:
    """渲染 Dashboard 页面。"""
    st.subheader("Dashboard 总览")
    val_df, recon_df, alert_df = _load_dashboard_frames()

    if val_df.empty and recon_df.empty and alert_df.empty:
        st.info("当前无可展示数据，请先在“数据导入与验收”页面执行流程。")
        return

    pass_rate = 0.0
    if not val_df.empty:
        pass_rate = float((val_df["validation_status"] == "PASSED").mean() * 100)

    expected_total = 0.0
    actual_total = 0.0
    diff_total = 0.0
    exception_count = 0
    if not recon_df.empty:
        recon_df["expected_share_amount"] = pd.to_numeric(recon_df["expected_share_amount"], errors="coerce").fillna(0.0)
        recon_df["actual_share_amount"] = pd.to_numeric(recon_df["actual_share_amount"], errors="coerce").fillna(0.0)
        recon_df["diff_amount"] = pd.to_numeric(recon_df["diff_amount"], errors="coerce").fillna(0.0)
        expected_total = float(recon_df["expected_share_amount"].sum())
        actual_total = float(recon_df["actual_share_amount"].sum())
        diff_total = float(recon_df["diff_amount"].sum())
        exception_count = int((recon_df["recon_status"] == "EXCEPTION").sum())

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("验收通过率", f"{pass_rate:.2f}%")
    col2.metric("应分总金额", f"{expected_total:,.2f}")
    col3.metric("实分总金额", f"{actual_total:,.2f}")
    col4.metric("对账异常笔数", f"{exception_count}")

    col5, col6 = st.columns(2)
    col5.metric("差异金额合计", f"{diff_total:,.2f}")
    col6.metric("告警总数", f"{len(alert_df)}")

    if not alert_df.empty:
        type_df = (
            alert_df.groupby("alert_type", as_index=False)
            .size()
            .sort_values("size", ascending=False)
        )
        fig_type = px.bar(
            type_df,
            x="alert_type",
            y="size",
            title="异常类型分布",
            labels={"alert_type": "异常类型", "size": "告警数"},
        )
        st.plotly_chart(fig_type, use_container_width=True)

    if not recon_df.empty:
        recon_df["date"] = pd.to_datetime(recon_df["date"], errors="coerce")
        trend_df = recon_df.groupby("date", as_index=False).agg(
            expected_share_amount=("expected_share_amount", "sum"),
            actual_share_amount=("actual_share_amount", "sum"),
            diff_amount=("diff_amount", "sum"),
        )
        fig_trend = px.line(
            trend_df,
            x="date",
            y=["expected_share_amount", "actual_share_amount", "diff_amount"],
            title="应分/实分/差异日趋势",
            labels={"value": "金额", "date": "日期", "variable": "指标"},
        )
        st.plotly_chart(fig_trend, use_container_width=True)

