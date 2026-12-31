import os
import sys
import tempfile
from pathlib import Path

# 测试用独立数据库 + 关闭 LLM 兜底
_db_fd, _db_path = tempfile.mkstemp(suffix=".db")
os.close(_db_fd)
os.environ["TCM_DB_PATH"] = _db_path
os.environ["TCM_LLM_ENABLE"] = "0"

SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from db import models  # noqa: E402


@pytest.fixture(scope="session")
def client():
    models.init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def token(client):
    r = client.post("/api/v1/doctor/login", json={"name": "zhang", "password": "tcm123456"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["token"]


@pytest.fixture(scope="session")
def auth(token):
    return {"Authorization": f"Bearer {token}"}
