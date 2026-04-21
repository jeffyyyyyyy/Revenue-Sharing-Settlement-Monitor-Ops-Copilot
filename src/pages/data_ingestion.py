"""
数据导入与验收页面。
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import streamlit as st

from src.config import settings
from src.db import get_db_session
from src.services.ingest_service import get_validation_summary_df, run_ingestion_validation


def render_data_ingestion_page() -> None:
    """渲染数据导入与验收页面。"""
    st.subheader("数据导入与验收")

    source = st.radio("数据来源", ["simulated", "csv"], horizontal=True)
    batch_id = st.text_input("验收批次号", value=f"BATCH_{datetime.now().strftime('%Y%m%d_%H%M%S')}")

    csv_path: str | None = None
    if source == "csv":
        uploaded = st.file_uploader("上传 CSV 文件", type=["csv"])
        if uploaded is not None:
            upload_dir = settings.data_dir / "uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            target_path = upload_dir / uploaded.name
            target_path.write_bytes(uploaded.getvalue())
            csv_path = str(target_path)
            st.success(f"已接收文件：{target_path}")

    if st.button("执行数据验收", type="primary"):
        try:
            with get_db_session() as session:
                _, summary = run_ingestion_validation(
                    session=session,
                    source=source,
                    batch_id=batch_id,
                    csv_path=csv_path,
                )
            st.success("验收执行成功。")
            st.json(asdict(summary))
        except Exception as exc:
            st.error(f"验收执行失败：{exc}")

    st.markdown("---")
    st.markdown("#### 验收结果明细")
    query_batch = st.text_input("查看批次（留空=全部）", value=batch_id)
    with get_db_session() as session:
        detail_df = get_validation_summary_df(session=session, batch_id=query_batch or None)
    if detail_df.empty:
        st.info("暂无验收结果。")
    else:
        st.dataframe(detail_df, use_container_width=True, hide_index=True)

