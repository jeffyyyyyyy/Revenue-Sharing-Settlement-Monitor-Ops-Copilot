"""
分成计算页面。
"""

from __future__ import annotations

from dataclasses import asdict

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import select

from src.db import get_db_session
from src.models import SettlementCalcResult
from src.services.settlement_service import run_settlement_and_reconciliation


def _load_calc_df() -> pd.DataFrame:
    """读取应分计算结果。"""
    with get_db_session() as session:
        rows = session.execute(
            select(
                SettlementCalcResult.date,
                SettlementCalcResult.store_id,
                SettlementCalcResult.expected_share_amount,
                SettlementCalcResult.calc_status,
                SettlementCalcResult.calc_reason,
            )
        ).all()
    return pd.DataFrame(rows, columns=["date", "store_id", "expected_share_amount", "calc_status", "calc_reason"])


def render_settlement_page() -> None:
    """渲染分成计算页面。"""
    st.subheader("分成计算")

    validation_batch_id = st.text_input("验收批次号（用于过滤通过数据）", value="PHASE4_DEMO")
    if st.button("执行分成计算与对账", type="primary"):
        try:
            with get_db_session() as session:
                _, _, summary = run_settlement_and_reconciliation(
                    session=session,
                    validation_batch_id=validation_batch_id or None,
                )
            st.success("计算完成。")
            st.json(asdict(summary))
        except Exception as exc:
            st.error(f"计算失败：{exc}")

    calc_df = _load_calc_df()
    if calc_df.empty:
        st.info("暂无计算结果，请先执行计算。")
        return

    calc_df["expected_share_amount"] = pd.to_numeric(calc_df["expected_share_amount"], errors="coerce").fillna(0.0)
    total_expected = calc_df["expected_share_amount"].sum()
    st.metric("应分总金额", f"{total_expected:,.2f}")

    status_df = calc_df.groupby("calc_status", as_index=False).size()
    fig = px.pie(status_df, names="calc_status", values="size", title="计算状态分布")
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### 分成计算明细")
    st.dataframe(calc_df.sort_values(["date", "store_id"]), use_container_width=True, hide_index=True)

