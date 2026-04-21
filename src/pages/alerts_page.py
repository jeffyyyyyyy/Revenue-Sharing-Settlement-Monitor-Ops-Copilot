"""
异常预警页面。
"""

from __future__ import annotations

from dataclasses import asdict

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import select

from src.db import get_db_session
from src.models import AlertLog
from src.services.alert_service import run_alert_generation


def _load_alert_df() -> pd.DataFrame:
    """读取告警结果。"""
    with get_db_session() as session:
        rows = session.execute(
            select(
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
        ).all()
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


def render_alerts_page() -> None:
    """渲染异常预警页面。"""
    st.subheader("异常预警")
    batch_id = st.text_input("验收批次号", value="PHASE4_DEMO")
    if st.button("生成预警", type="primary"):
        try:
            with get_db_session() as session:
                _, summary = run_alert_generation(session=session, validation_batch_id=batch_id or None)
            st.success("预警生成完成。")
            st.json(asdict(summary))
        except Exception as exc:
            st.error(f"预警生成失败：{exc}")

    alert_df = _load_alert_df()
    if alert_df.empty:
        st.info("暂无告警记录。")
        return

    alert_df["date"] = pd.to_datetime(alert_df["date"], errors="coerce")
    type_df = alert_df.groupby("alert_type", as_index=False).size().sort_values("size", ascending=False)
    fig_type = px.bar(type_df, x="alert_type", y="size", title="告警类型分布")
    st.plotly_chart(fig_type, use_container_width=True)

    sev_df = alert_df.groupby("severity", as_index=False).size().sort_values("size", ascending=False)
    fig_sev = px.pie(sev_df, names="severity", values="size", title="严重等级分布")
    st.plotly_chart(fig_sev, use_container_width=True)

    st.markdown("#### 告警明细")
    st.dataframe(alert_df.sort_values(["date", "severity"], ascending=[False, True]), use_container_width=True, hide_index=True)

