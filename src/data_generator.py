"""
模拟数据生成模块。

目标：
1. 生成至少 50 家门店、30 天经营数据
2. 注入可演示异常（缺失、重复、延迟、波动、实分差异、授权失败）
3. 提供一键灌数入口，便于 Streamlit 和面试演示
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import random
from typing import Dict, List, Sequence, Tuple

from sqlalchemy import delete
from sqlalchemy.orm import Session

from src.config import settings
from src.db import get_db_session
from src.models import ActualSettlement, ContractRule, DailyRevenue, StoreMaster


@dataclass(frozen=True)
class GenerationConfig:
    """造数参数配置。"""

    store_count: int = 60
    days: int = 30
    random_seed: int = 42

    # 异常比例（可控，适合演示）
    missing_ratio: float = 0.04
    duplicate_ratio: float = 0.03
    delayed_ratio: float = 0.08
    spike_ratio: float = 0.05
    diff_ratio: float = 0.08
    bank_auth_fail_ratio: float = 0.05


def _random_open_date(rng: random.Random, start_year: int = 2022) -> date:
    """生成门店开业日期。"""
    base = date(start_year, 1, 1)
    return base + timedelta(days=rng.randint(0, 1200))


def _build_store_master(config: GenerationConfig, rng: random.Random) -> List[StoreMaster]:
    """生成门店主数据。"""
    brands = ["TeaPlus", "BurgerHub", "NoodleGo", "CoffeeBox"]
    regions_cities: Dict[str, Sequence[str]] = {
        "华东": ["上海", "杭州", "南京", "苏州"],
        "华南": ["深圳", "广州", "佛山", "东莞"],
        "华北": ["北京", "天津", "石家庄", "济南"],
        "西南": ["成都", "重庆", "昆明", "贵阳"],
    }
    partner_ids = ["P1001", "P1002", "P1003", "P1004", "P1005"]

    stores: List[StoreMaster] = []
    for i in range(1, config.store_count + 1):
        region = rng.choice(list(regions_cities.keys()))
        city = rng.choice(list(regions_cities[region]))
        brand = rng.choice(brands)
        partner_id = rng.choice(partner_ids)
        status = "ACTIVE" if rng.random() > 0.08 else "INACTIVE"
        stores.append(
            StoreMaster(
                store_id=f"S{i:04d}",
                store_name=f"{brand}-{city}-{i:03d}店",
                brand_name=brand,
                partner_id=partner_id,
                region=region,
                city=city,
                contract_status=status,
                open_date=_random_open_date(rng),
            )
        )
    return stores


def _build_contract_rules(stores: Sequence[StoreMaster], rng: random.Random) -> List[ContractRule]:
    """根据门店生成合同规则。"""
    today = date.today()
    rules: List[ContractRule] = []
    for store in stores:
        share_ratio = round(rng.uniform(0.08, 0.2), 4)
        start_date = today - timedelta(days=rng.randint(120, 360))
        end_date = today + timedelta(days=rng.randint(120, 360))
        rules.append(
            ContractRule(
                store_id=store.store_id,
                share_ratio=share_ratio,
                contract_start_date=start_date,
                contract_end_date=end_date,
                min_share_amount=round(rng.uniform(30, 80), 2),
                max_share_amount=round(rng.uniform(500, 1200), 2),
                contract_status=store.contract_status,
            )
        )
    return rules


def _brand_base_gross(brand: str) -> float:
    """品牌收入基准（不同品牌差异化）。"""
    mapping = {
        "TeaPlus": 6800.0,
        "BurgerHub": 9200.0,
        "NoodleGo": 5400.0,
        "CoffeeBox": 7600.0,
    }
    return mapping.get(brand, 7000.0)


def _generate_daily_revenue(
    stores: Sequence[StoreMaster],
    config: GenerationConfig,
    rng: random.Random,
) -> Tuple[List[DailyRevenue], List[Tuple[str, date]]]:
    """
    生成每日经营数据，并返回被标记为缺失的 (store_id, date) 对。

    缺失异常通过“跳过生成记录”实现，更贴近真实数据缺口场景。
    """
    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=config.days - 1)

    all_pairs = [(store.store_id, start_date + timedelta(days=i)) for store in stores for i in range(config.days)]
    missing_count = max(1, int(len(all_pairs) * config.missing_ratio))
    missing_pairs = set(rng.sample(all_pairs, k=missing_count))

    delayed_count_target = max(1, int(len(all_pairs) * config.delayed_ratio))
    delayed_pairs = set(rng.sample(all_pairs, k=delayed_count_target))

    spike_count_target = max(1, int(len(all_pairs) * config.spike_ratio))
    spike_pairs = set(rng.sample(all_pairs, k=spike_count_target))

    rows: List[DailyRevenue] = []
    for store in stores:
        base_gross = _brand_base_gross(store.brand_name)
        for offset in range(config.days):
            biz_date = start_date + timedelta(days=offset)
            pair = (store.store_id, biz_date)
            if pair in missing_pairs:
                continue

            # 周末轻微上浮，工作日回归常态
            weekend_factor = 1.15 if biz_date.weekday() >= 5 else 1.0
            noise = rng.uniform(0.78, 1.22)
            gross = base_gross * weekend_factor * noise

            if pair in spike_pairs:
                # 注入异常波动（突增或突降）
                gross *= rng.choice([0.4, 1.8])

            refund_rate = rng.uniform(0.01, 0.13)
            refund = gross * refund_rate
            net = max(0.0, gross - refund)

            if pair in delayed_pairs:
                upload_dt = datetime.combine(biz_date + timedelta(days=1), time(hour=settings.upload_deadline_hour + 3))
            else:
                upload_hour = rng.randint(6, settings.upload_deadline_hour)
                upload_dt = datetime.combine(biz_date + timedelta(days=1), time(hour=upload_hour, minute=rng.randint(0, 55)))

            rows.append(
                DailyRevenue(
                    date=biz_date,
                    store_id=store.store_id,
                    gross_revenue=round(gross, 2),
                    refund_amount=round(refund, 2),
                    net_revenue=round(net, 2),
                    upload_time=upload_dt,
                    source_file="simulated_daily_revenue.csv",
                    ingest_batch_id=f"BATCH_{biz_date.strftime('%Y%m%d')}",
                )
            )
    return rows, list(missing_pairs)


def _inject_duplicate_uploads(
    rows: List[DailyRevenue],
    config: GenerationConfig,
    rng: random.Random,
) -> List[DailyRevenue]:
    """复制部分记录并变更批次号，模拟重复上传。"""
    duplicate_count = max(1, int(len(rows) * config.duplicate_ratio))
    sampled = rng.sample(rows, k=duplicate_count)
    duplicates: List[DailyRevenue] = []
    for row in sampled:
        duplicates.append(
            DailyRevenue(
                date=row.date,
                store_id=row.store_id,
                gross_revenue=row.gross_revenue,
                refund_amount=row.refund_amount,
                net_revenue=row.net_revenue,
                upload_time=row.upload_time + timedelta(minutes=15),
                source_file="simulated_daily_revenue_retry.csv",
                ingest_batch_id=f"{row.ingest_batch_id}_RETRY",
            )
        )
    return rows + duplicates


def _is_contract_valid(contract: ContractRule, biz_date: date) -> bool:
    """判断合同在业务日期是否有效。"""
    if contract.contract_status != "ACTIVE":
        return False
    return contract.contract_start_date <= biz_date <= contract.contract_end_date


def _calc_expected_share(net_revenue: float, contract: ContractRule, biz_date: date) -> float:
    """用与后续模块一致的基础规则估算应分。"""
    if not _is_contract_valid(contract, biz_date):
        return 0.0
    if net_revenue <= 0:
        return 0.0
    amount = net_revenue * contract.share_ratio
    amount = max(float(contract.min_share_amount), amount)
    amount = min(float(contract.max_share_amount), amount)
    return round(amount, 2)


def _build_actual_settlement(
    revenue_rows: Sequence[DailyRevenue],
    contract_map: Dict[str, ContractRule],
    config: GenerationConfig,
    rng: random.Random,
) -> List[ActualSettlement]:
    """
    生成实际分成数据，并注入实分差异/授权失败。

    注意：重复上传数据不应重复生成实分，因此按 (date, store_id) 去重。
    """
    dedup_map: Dict[Tuple[date, str], DailyRevenue] = {}
    for row in revenue_rows:
        key = (row.date, row.store_id)
        if key not in dedup_map:
            dedup_map[key] = row

    rows = list(dedup_map.values())
    diff_count = max(1, int(len(rows) * config.diff_ratio))
    bank_fail_count = max(1, int(len(rows) * config.bank_auth_fail_ratio))

    diff_indices = set(rng.sample(range(len(rows)), k=diff_count))
    bank_fail_indices = set(rng.sample(range(len(rows)), k=bank_fail_count))

    settlements: List[ActualSettlement] = []
    for idx, row in enumerate(rows):
        contract = contract_map[row.store_id]
        expected = _calc_expected_share(float(row.net_revenue), contract, row.date)

        bank_auth_status = "VALID"
        settlement_status = "SUCCESS"
        actual = expected

        if idx in bank_fail_indices:
            bank_auth_status = "INVALID"
            settlement_status = "FAILED"
            actual = 0.0
        elif idx in diff_indices:
            # 注入实分偏差（+/- 5%~35%）
            direction = rng.choice([-1, 1])
            delta_ratio = rng.uniform(0.05, 0.35)
            actual = max(0.0, expected * (1 + direction * delta_ratio))

        settlements.append(
            ActualSettlement(
                date=row.date,
                store_id=row.store_id,
                actual_share_amount=round(actual, 2),
                settlement_status=settlement_status,
                bank_auth_status=bank_auth_status,
                actual_settlement_time=datetime.combine(row.date + timedelta(days=1), time(hour=18, minute=rng.randint(0, 59))),
            )
        )

    return settlements


def _truncate_seed_tables(session: Session) -> None:
    """清空当前阶段涉及的主表，便于重复演示。"""
    session.execute(delete(ActualSettlement))
    session.execute(delete(DailyRevenue))
    session.execute(delete(ContractRule))
    session.execute(delete(StoreMaster))


def seed_demo_data(session: Session, config: GenerationConfig | None = None) -> Dict[str, int]:
    """
    灌入演示数据。

    Returns:
        dict: 各类数据量统计，便于控制台打印和后续页面展示。
    """
    config = config or GenerationConfig()
    rng = random.Random(config.random_seed)

    _truncate_seed_tables(session)

    stores = _build_store_master(config, rng)
    contracts = _build_contract_rules(stores, rng)
    revenue_rows, missing_pairs = _generate_daily_revenue(stores, config, rng)
    revenue_rows = _inject_duplicate_uploads(revenue_rows, config, rng)
    contract_map = {item.store_id: item for item in contracts}
    settlements = _build_actual_settlement(revenue_rows, contract_map, config, rng)

    session.add_all(stores)
    session.add_all(contracts)
    session.add_all(revenue_rows)
    session.add_all(settlements)

    # 函数外层会统一 commit
    unique_store_date_pairs = {(r.date, r.store_id) for r in revenue_rows}
    duplicate_count = len(revenue_rows) - len(unique_store_date_pairs)
    return {
        "store_master": len(stores),
        "contract_rule": len(contracts),
        "daily_revenue": len(revenue_rows),
        "actual_settlement": len(settlements),
        "missing_pairs": len(missing_pairs),
        "duplicate_uploads": duplicate_count,
    }


def run_seed_pipeline(config: GenerationConfig | None = None) -> Dict[str, int]:
    """在独立会话中执行灌数流程。"""
    with get_db_session() as session:
        return seed_demo_data(session=session, config=config)


def main() -> None:
    """命令行执行入口。"""
    stats = run_seed_pipeline()
    print("Seed demo data completed.")
    for key, value in stats.items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    main()

