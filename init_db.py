"""
数据库初始化脚本。

用途:
1. 创建目录
2. 创建所有核心表
3. 可选灌入模拟样例数据
"""

from __future__ import annotations

import argparse

from src.config import settings
from src.db import Base, engine

# 显式导入模型，确保 SQLAlchemy 能注册全部表
from src import models  # noqa: F401
from src.data_generator import run_seed_pipeline


def ensure_directories() -> None:
    """初始化运行所需目录。"""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    settings.docs_dir.mkdir(parents=True, exist_ok=True)


def init_database() -> None:
    """创建数据库表结构。"""
    Base.metadata.create_all(bind=engine)


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="Initialize settlement demo database.")
    parser.add_argument(
        "--with-sample",
        action="store_true",
        help="初始化后自动灌入样例数据",
    )
    return parser.parse_args()


def main() -> None:
    """脚本入口。"""
    args = parse_args()
    ensure_directories()
    init_database()
    print(f"Database initialized: {settings.db_path}")
    if args.with_sample:
        stats = run_seed_pipeline()
        print("Sample data seeded.")
        for key, value in stats.items():
            print(f"- {key}: {value}")
    else:
        print("Tip: run `python init_db.py --with-sample` to seed demo data.")


if __name__ == "__main__":
    main()

