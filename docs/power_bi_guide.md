# Power BI 接入指南（阶段 7）

本文档说明如何把本项目产出的 BI 主题数据接入 Power BI，用于面试演示。

---

## 1. 已提供的 BI 主题表

导出目录：`data/sample_exports/`

- `bi_kpi_daily.csv`
- `bi_alert_summary.csv`
- `bi_partner_quality.csv`
- `bi_region_summary.csv`
- `bi_store_exception_detail.csv`

对应分析场景：

- 日级运营 KPI 看板
- 异常类型趋势分析
- 合作方数据质量排名
- 区域异常分布
- 异常门店明细下钻（Top 异常门店）

---

## 2. 一键生成导出文件

建议执行顺序：

1. 初始化并灌样例数据  
   `python init_db.py --with-sample`
2. 跑验收  
   `run_ingestion_validation(..., batch_id='PHASE4_DEMO')`
3. 跑分成计算与对账  
   `run_settlement_and_reconciliation(..., validation_batch_id='PHASE4_DEMO')`
4. 跑告警  
   `run_alert_generation(..., validation_batch_id='PHASE4_DEMO')`
5. 导出 BI 表  
   `export_bi_tables_to_csv(..., validation_batch_id='PHASE4_DEMO')`

> 在后续 Streamlit 页面中，会把上述步骤包装成可点击按钮。

---

## 3. Power BI Desktop 导入步骤

1. 打开 Power BI Desktop；
2. 点击“获取数据” -> “文本/CSV”；
3. 依次导入 `data/sample_exports` 下的 5 个 CSV；
4. 在模型视图中建立常用关系：
   - `bi_store_exception_detail[store_id]` 可作为明细下钻键
   - 其他表建议通过 `date` 字段联动筛选
5. 创建切片器：
   - 日期（`date`）
   - 合作方（`partner_id`）
   - 区域（`region`）
   - 异常类型（`alert_type`）

---

## 4. 推荐可视化（面试演示版）

- KPI 卡片：上传成功率、验收通过率、异常门店数、应分总额、实分总额、差异金额、授权完成率
- 趋势图：按日异常数、按日差异金额
- 堆叠柱图：各异常类型分布（`bi_alert_summary`）
- 条形图：合作方异常排名（`bi_partner_quality`）
- 地图/条形图：区域异常分布（`bi_region_summary`）
- 明细表：异常门店详情（`bi_store_exception_detail`）

---

## 5. 指标口径说明（简版）

- 上传成功率：当前版本按有上传记录日期记为 1（后续可引入应上传基准表优化）
- 验收通过率：`validation_status = PASSED` / 验收总条数
- 异常门店数：`recon_status = EXCEPTION` 的门店数
- 差异金额：`actual_share_amount - expected_share_amount` 汇总
- 银行授权完成率：`recon_reason != BANK_AUTH_INVALID` / 对账总条数

---

## 6. 演示话术建议

可以按“业务闭环”讲述：

1. 先看 `bi_kpi_daily` 的日级健康度；
2. 再看 `bi_alert_summary` 定位异常类型；
3. 用 `bi_partner_quality` 和 `bi_region_summary` 定位责任归属；
4. 最后用 `bi_store_exception_detail` 下钻到门店与异常明细，形成运营动作闭环。

