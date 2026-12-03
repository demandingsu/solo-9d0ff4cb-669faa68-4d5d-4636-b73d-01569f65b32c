"""运行配置与路径。

所有可变数据（SQLite、上传的 PNG、补拍单快照）都放在 DATA_DIR 下，
容器中默认 /app/data 并由 Docker Compose 绑定到宿主机 ./data。
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 工作室口令默认值：Docker Compose 通过 STUDIO_PASSWORD 注入（见 docker-compose.yml）。
# 未设置环境变量时本地 `python run.py` 使用此默认口令，保证开箱可用；
# 生产/交付环境应在 Compose 或 .env 中改成自己的口令。
DEFAULT_STUDIO_PASSWORD = "stopmotion-studio"


def studio_password() -> str:
    """本次进程生效的工作室口令（环境变量优先，空值回退默认）。"""
    return os.environ.get("STUDIO_PASSWORD") or DEFAULT_STUDIO_PASSWORD


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


def data_dir() -> Path:
    raw = os.environ.get("DATA_DIR")
    return Path(raw).expanduser() if raw else PROJECT_ROOT / "data"


HOST = os.environ.get("HOST", "0.0.0.0")
PORT = _env_int("PORT", 8000)
MAX_UPLOAD_MB = _env_int("MAX_UPLOAD_MB", 64)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

DATA_DIR = data_dir()
DB_PATH = DATA_DIR / "app.db"
SECRET_KEY_FILE = DATA_DIR / "secret_key"
IMAGES_DIR = DATA_DIR / "images"
FRAMES_DIR = IMAGES_DIR / "frames"
ORDERS_DIR = IMAGES_DIR / "orders"
SHARES_DIR = IMAGES_DIR / "shares"

ALL_DIRS = (DATA_DIR, IMAGES_DIR, FRAMES_DIR, ORDERS_DIR, SHARES_DIR)


def ensure_dirs() -> None:
    for d in ALL_DIRS:
        d.mkdir(parents=True, exist_ok=True)
