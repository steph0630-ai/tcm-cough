import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "storage"
LOG_DIR = BASE_DIR / "logs"
DB_PATH = Path(os.environ.get("TCM_DB_PATH", BASE_DIR / "tcm.db"))

STORAGE_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

# JWT
JWT_SECRET = os.environ.get("TCM_JWT_SECRET", "tcm-cough-dev-secret-change-me")
JWT_EXPIRE_MINUTES = int(os.environ.get("TCM_JWT_EXPIRE_MINUTES", "720"))

# 默认医生账号（首次启动写入；生产环境请通过环境变量覆盖）
DEFAULT_DOCTOR_USERNAME = os.environ.get("TCM_DOCTOR_USERNAME", "zhang")
DEFAULT_DOCTOR_NAME = os.environ.get("TCM_DOCTOR_NAME", "张医生")
DEFAULT_DOCTOR_PASSWORD = os.environ.get("TCM_DOCTOR_PASSWORD", "tcm123456")

# LLM（仅归一化兜底与解释；未配置 API Key 时自动降级为纯词典模式）
LLM_API_KEY = os.environ.get("TCM_LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get("TCM_LLM_BASE_URL", "https://right.codes/codex/v1")
LLM_MODEL = os.environ.get("TCM_LLM_MODEL", "gpt-5.5")
LLM_TIMEOUT = float(os.environ.get("TCM_LLM_TIMEOUT", "12"))
LLM_MAX_RETRIES = int(os.environ.get("TCM_LLM_MAX_RETRIES", "2"))
LLM_ENABLED = os.environ.get("TCM_LLM_ENABLE", "1") == "1"

DISCLAIMER = "本结果仅供学习研究参考，不能替代医师面诊"
