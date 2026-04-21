"""
BI 导出页面。
"""

from __future__ import annotations

from dataclasses import asdict

import pandas as pd
import streamlit as st

from src.config import settings
from src.db import get_db_session
from src.services.bi_service import export_bi_tables_to_csv


def render_bi_page() -> None:
    """渲染 BI 导出页面。"""
    st.subheader("BI 导出")
    st.caption(f"导出目录：`{settings.export_dir}`")

    batch_id = st.text_input("验收批次号（用于口径一致）", value="PHASE4_DEMO")
    if st.button("导出 BI 主题表 CSV", type="primary"):
        try:
            with get_db_session() as session:
                tables, summary = export_bi_tables_to_csv(
                    session=session,
                    validation_batch_id=batch_id or None,
                )
            st.success("导出完成。")
            st.json(asdict(summary))

            table_name = st.selectbox("预览导出表", list(tables.keys()))
            st.dataframe(tables[table_name], use_container_width=True, hide_index=True)
        except Exception as exc:
            st.error(f"导出失败：{exc}")

    st.markdown("#### 已导出文件")
    csv_files = sorted(settings.export_dir.glob("*.csv"))
    if not csv_files:
        st.info("当前目录暂无 CSV，请先点击导出按钮。")
        return
    file_df = pd.DataFrame(
        [{"file_name": f.name, "size_kb": round(f.stat().st_size / 1024, 2)} for f in csv_files]
    )
    st.dataframe(file_df, use_container_width=True, hide_index=True)

