"""
Streamlit 应用入口（阶段 9）。
"""

from __future__ import annotations

import streamlit as st

from src.pages.about_page import render_about_page
from src.pages.ai_page import render_ai_page
from src.pages.alerts_page import render_alerts_page
from src.pages.bi_page import render_bi_page
from src.pages.dashboard import render_dashboard_page
from src.pages.data_ingestion import render_data_ingestion_page
from src.pages.reconciliation_page import render_reconciliation_page
from src.pages.settlement_page import render_settlement_page


st.set_page_config(
    page_title="清结算运营支持系统 MVP",
    page_icon=":bar_chart:",
    layout="wide",
)


def main() -> None:
    """应用主入口。"""
    st.title("收入分成融资清结算运营支持系统（MVP）")
    st.caption("适用于面试演示：数据接入 -> 验收 -> 分成 -> 对账 -> 预警 -> BI -> AI Copilot")

    page_options = {
        "Dashboard 总览": render_dashboard_page,
        "数据导入与验收": render_data_ingestion_page,
        "分成计算": render_settlement_page,
        "对账结果": render_reconciliation_page,
        "异常预警": render_alerts_page,
        "BI 导出": render_bi_page,
        "AI 助手": render_ai_page,
        "项目说明": render_about_page,
    }

    st.sidebar.header("功能菜单")
    selected_page = st.sidebar.radio("请选择页面", list(page_options.keys()))
    page_options[selected_page]()


if __name__ == "__main__":
    main()

