# 收入分成融资清结算运营支持系统（MVP）

一个面向“门店收入分成融资”场景的清结算运营支持系统示例项目，重点体现：

- 数据接入与验收
- 分成计算与对账
- 异常预警与运营动作
- BI 主题数据准备
- AI 运营 Copilot

---

## 1. 项目背景

在收入分成融资业务中，平台会按门店每日净收入进行分成扣款。真实运营中常见问题包括：

- 合作方数据晚到/漏传/重传
- 合同规则复杂，计算口径容易出错
- 应分与实分不一致，需快速对账归因
- 银行授权失效导致扣款失败
- 运营同学需要可解释的异常总结和处理建议

本项目目标是提供一个可运行、可扩展、可复用的清结算流程 MVP，用于快速验证业务规则与运营机制。

---

## 2. 功能说明

### 已实现业务闭环

1. **基础数据与模拟数据生成**  
   生成 60 家门店、30 天经营数据，并注入缺失、延迟、重复、波动、实分差异、授权失败异常。

2. **数据导入与验收**  
   支持模拟数据和 CSV 接入；按 7 条规则输出 `validation_result`。

3. **分成计算**  
   基于合同状态、分成比例、封顶封底规则计算 `expected_share_amount`，输出 `settlement_calc_result`。

4. **对账分析**  
   对比应分和实分，识别差异超阈值、应分非零实分为零、授权失效等问题，输出 `reconciliation_result`。

5. **异常预警**  
   生成 `alert_log`，覆盖 `DATA_MISSING`、`DATA_DELAYED`、`DUPLICATE_UPLOAD`、`REVENUE_SPIKE`、`SETTLEMENT_DIFF`、`BANK_AUTH_INVALID`。

6. **BI 数据导出**  
   导出 5 张主题表：`bi_kpi_daily`、`bi_alert_summary`、`bi_partner_quality`、`bi_region_summary`、`bi_store_exception_detail`。

7. **AI 助手（运营 Copilot）**  
   支持本地 fallback（异常总结/排查建议/SOP 问答）与外部 LLM 接口预留（`API_KEY` + `BASE_URL`）。

8. **Streamlit 多页面演示前端**  
   包含 Dashboard、导入验收、分成计算、对账、预警、BI 导出、AI 助手、项目说明。

---

## 3. 技术栈

- Python 3.11+
- Streamlit
- SQLite
- SQLAlchemy
- Pandas
- Plotly
- python-dotenv
- OpenAI SDK（用于兼容接口调用）

---

## 4. 项目结构

```text
project_root/
  app.py
  init_db.py
  requirements.txt
  README.md
  .env.example
  data/
    sample_exports/
  docs/
    sop_docs.md
    power_bi_guide.md
  src/
    config.py
    db.py
    models.py
    data_generator.py
    validators.py
    settlement.py
    reconciliation.py
    alerts.py
    bi_export.py
    ai_assistant.py
    services/
      ingest_service.py
      settlement_service.py
      alert_service.py
      bi_service.py
    pages/
      dashboard.py
      data_ingestion.py
      settlement_page.py
      reconciliation_page.py
      alerts_page.py
      bi_page.py
      ai_page.py
      about_page.py
```

---

## 5. 启动方式

### 5.1 安装依赖

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 5.2 初始化数据库与样例数据

```bash
python init_db.py --with-sample
```

### 5.3 启动前端

```bash
streamlit run app.py
```

浏览器访问：`http://localhost:8501`

---

## 6. 页面说明

- **Dashboard 总览**：查看验收通过率、应分实分、差异和告警分布
- **数据导入与验收**：执行模拟/CSV 验收并查看明细
- **分成计算**：执行计算与对账编排流程
- **对账结果**：查看状态分布、差异趋势、明细
- **异常预警**：生成告警并查看类型/等级分布
- **BI 导出**：导出并预览 5 张 BI 主题表
- **AI 助手**：运营问答（fallback/LLM）
- **项目说明**：项目定位与面试亮点

---

## 7. Power BI 接入说明

本项目已导出可直接使用的 CSV 文件到 `data/sample_exports/`，详细步骤见：

- `docs/power_bi_guide.md`

建议先用 `bi_kpi_daily` 做 KPI 看板，再联动 `bi_alert_summary`、`bi_partner_quality`、`bi_region_summary`、`bi_store_exception_detail` 做异常下钻。

---

## 8. 项目亮点

- **业务闭环完整**：从“数据上报”到“运营动作”全链路打通
- **规则可解释**：每条校验/对账/告警都有明确原因字段
- **贴近岗位职责**：清结算运营常见问题全部覆盖
- **数据产品思维**：不止处理逻辑，还包含 BI 主题层设计
- **AI 助手务实**：先规则可用，再扩展外部 LLM
- **工程可运行**：本地 SQLite 一键起步，模块清晰易维护

---

## 9. 后续可优化方向

- 引入 Alembic 管理数据库迁移
- 增加单元测试和数据质量回归测试
- 增加 BI 指标口径说明与数据血缘图
- 增加任务调度（如 Airflow）模拟日常批处理
- 增强 AI 助手：引入历史处理记录与结构化工单闭环

