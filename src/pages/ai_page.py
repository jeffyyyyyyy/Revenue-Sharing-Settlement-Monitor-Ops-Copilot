"""
AI 助手页面。
"""

from __future__ import annotations

import streamlit as st

from src.db import get_db_session
from src.ai_assistant import answer_ops_question


def render_ai_page() -> None:
    """渲染 AI 助手页面。"""
    st.subheader("AI 助手（运营 Copilot）")
    st.caption("支持异常总结、排查建议、SOP 问答；若配置 API_KEY + BASE_URL 自动切换外部模型。")

    question = st.text_area(
        "请输入问题",
        value="今天为什么异常门店数上升？",
        height=100,
    )
    use_target_date = st.checkbox("指定日期提问", value=False)
    target_date = st.date_input("目标日期", disabled=not use_target_date)

    if st.button("提问", type="primary"):
        if not question.strip():
            st.warning("请输入问题后再提交。")
            return
        try:
            with get_db_session() as session:
                response = answer_ops_question(
                    session=session,
                    question=question.strip(),
                    target_date=target_date if use_target_date else None,
                )
            st.success(f"回答模式：{response.mode}")
            st.markdown(response.answer.replace("\n", "  \n"))
        except Exception as exc:
            st.error(f"AI 助手调用失败：{exc}")

