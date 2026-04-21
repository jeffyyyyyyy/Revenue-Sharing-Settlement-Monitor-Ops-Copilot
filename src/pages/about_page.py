"""
项目说明页面。
"""

from __future__ import annotations

import streamlit as st


def render_about_page() -> None:
    """渲染项目说明。"""
    st.subheader("项目说明")
    st.markdown(
        """
### 项目定位
本项目用于模拟“门店收入分成融资”的清结算运营支持场景，强调可演示、可讲解、可复现。

### 业务闭环
1. 数据接入与验收  
2. 分成计算  
3. 应分实分对账  
4. 异常预警  
5. BI 数据导出  
6. AI 运营 Copilot

### 面试展示亮点
- 规则可解释：每条异常都有原因和建议动作  
- 数据产品思维：具备主题层和指标口径  
- 工程实现完整：本地一键初始化、全链路可运行
"""
    )

