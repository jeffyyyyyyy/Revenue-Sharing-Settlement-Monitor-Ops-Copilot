"""
项目配置模块。

统一维护数据库路径、目录路径和业务参数，便于后续扩展。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    """应用配置对象。"""

    project_root: Path
    data_dir: Path
    export_dir: Path
    docs_dir: Path
    db_path: Path
    database_url: str
    upload_deadline_hour: int
    recon_diff_threshold: float
    revenue_spike_threshold: float
    api_key: str
    base_url: str


def _resolve_project_root() -> Path:
    """
    解析项目根目录。

    当前文件位于 `src/`，其上一级即为项目根目录。
    """
    return Path(__file__).resolve().parent.parent


def get_settings() -> Settings:
    """读取环境变量并返回结构化配置。"""
    project_root = _resolve_project_root()
    data_dir = project_root / "data"
    export_dir = data_dir / "sample_exports"
    docs_dir = project_root / "docs"
    db_path = Path(os.getenv("DB_PATH", str(data_dir / "settlement_demo.db")))

    # SQLite URL 统一使用正斜杠，避免跨平台路径问题
    database_url = f"sqlite:///{db_path.as_posix()}"

    return Settings(
        project_root=project_root,
        data_dir=data_dir,
        export_dir=export_dir,
        docs_dir=docs_dir,
        db_path=db_path,
        database_url=database_url,
        upload_deadline_hour=int(os.getenv("UPLOAD_DEADLINE_HOUR", "11")),
        recon_diff_threshold=float(os.getenv("RECON_DIFF_THRESHOLD", "50")),
        revenue_spike_threshold=float(os.getenv("REVENUE_SPIKE_THRESHOLD", "0.5")),
        api_key=os.getenv("API_KEY", ""),
        base_url=os.getenv("BASE_URL", ""),
    )


settings = get_settings()

