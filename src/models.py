"""
核心数据模型定义。
"""

from __future__ import annotations

from sqlalchemy import Date, DateTime, Float, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base


class StoreMaster(Base):
    """门店主数据。"""

    __tablename__ = "store_master"

    store_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    store_name: Mapped[str] = mapped_column(String(128), nullable=False)
    brand_name: Mapped[str] = mapped_column(String(64), nullable=False)
    partner_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    open_date: Mapped[Date] = mapped_column(Date, nullable=False)


class ContractRule(Base):
    """合同分成规则。"""

    __tablename__ = "contract_rule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    share_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    contract_start_date: Mapped[Date] = mapped_column(Date, nullable=False)
    contract_end_date: Mapped[Date] = mapped_column(Date, nullable=False)
    min_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    max_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=99999999)
    contract_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")


class DailyRevenue(Base):
    """每日经营收入数据。"""

    __tablename__ = "daily_revenue"
    __table_args__ = (
        UniqueConstraint("date", "store_id", "ingest_batch_id", name="uq_revenue_date_store_batch"),
        Index("ix_daily_revenue_date_store", "date", "store_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    gross_revenue: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    refund_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    net_revenue: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    upload_time: Mapped[DateTime] = mapped_column(DateTime, nullable=False)
    source_file: Mapped[str] = mapped_column(String(128), nullable=False, default="simulated")
    ingest_batch_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class ActualSettlement(Base):
    """实际分成执行结果。"""

    __tablename__ = "actual_settlement"
    __table_args__ = (UniqueConstraint("date", "store_id", name="uq_actual_settlement_date_store"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    actual_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    settlement_status: Mapped[str] = mapped_column(String(16), nullable=False, default="SUCCESS")
    bank_auth_status: Mapped[str] = mapped_column(String(16), nullable=False, default="VALID")
    actual_settlement_time: Mapped[DateTime] = mapped_column(DateTime, nullable=False)


class ValidationResult(Base):
    """数据验收结果。"""

    __tablename__ = "validation_result"
    __table_args__ = (Index("ix_validation_batch", "batch_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String(64), nullable=False)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    validation_status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_reason: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class SettlementCalcResult(Base):
    """应分计算结果。"""

    __tablename__ = "settlement_calc_result"
    __table_args__ = (UniqueConstraint("date", "store_id", name="uq_calc_date_store"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    expected_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    calc_status: Mapped[str] = mapped_column(String(16), nullable=False)
    calc_reason: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class ReconciliationResult(Base):
    """应分与实分对账结果。"""

    __tablename__ = "reconciliation_result"
    __table_args__ = (UniqueConstraint("date", "store_id", name="uq_recon_date_store"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    expected_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    actual_share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    diff_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    recon_status: Mapped[str] = mapped_column(String(16), nullable=False)
    recon_reason: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class AlertLog(Base):
    """异常预警日志。"""

    __tablename__ = "alert_log"

    alert_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    date: Mapped[Date] = mapped_column(Date, nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    partner_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    brand_name: Mapped[str] = mapped_column(String(64), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    suggested_action: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")

