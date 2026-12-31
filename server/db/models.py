import hashlib
import hmac
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

from core import config

_init_lock = threading.Lock()
_initialized = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS patient (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS preconsultation (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    patient_id INTEGER NOT NULL,
    patient_name TEXT NOT NULL DEFAULT '',
    patient_sex TEXT NOT NULL DEFAULT '',
    patient_age TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL,
    matched_json TEXT NOT NULL DEFAULT '[]',
    ai_result_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS doctor (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    dept TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS emr_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    preconsult_id TEXT NOT NULL,
    doctor_id INTEGER NOT NULL,
    chief_complaint TEXT NOT NULL DEFAULT '',
    present_illness TEXT NOT NULL DEFAULT '',
    past_history TEXT NOT NULL DEFAULT '',
    family_history TEXT NOT NULL DEFAULT '',
    vital_signs TEXT NOT NULL DEFAULT '',
    physical_exam TEXT NOT NULL DEFAULT '',
    specialty_exam TEXT NOT NULL DEFAULT '',
    tcm_four_diagnosis TEXT NOT NULL DEFAULT '',
    syndrome_basis TEXT NOT NULL DEFAULT '',
    auxiliary_exam TEXT NOT NULL DEFAULT '',
    tongue_pulse TEXT NOT NULL DEFAULT '',
    final_syndrome TEXT NOT NULL DEFAULT '',
    treatment TEXT NOT NULL DEFAULT '',
    formula TEXT NOT NULL DEFAULT '',
    diagnosis TEXT NOT NULL DEFAULT '',
    disposal TEXT NOT NULL DEFAULT '',
    herbs_text TEXT NOT NULL DEFAULT '',
    prescription_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS adoption_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    preconsult_id TEXT NOT NULL,
    doctor_id INTEGER NOT NULL,
    field TEXT NOT NULL,
    action TEXT NOT NULL,
    before TEXT NOT NULL DEFAULT '',
    after TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_preconsult_status ON preconsultation(status);
CREATE INDEX IF NOT EXISTS idx_adoption_preconsult ON adoption_log(preconsult_id);
CREATE INDEX IF NOT EXISTS idx_emr_preconsult ON emr_record(preconsult_id);
"""


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or hashlib.sha256(f"{datetime.now().timestamp()}{password}".encode()).hexdigest()[:16]
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return hmac.compare_digest(calc, digest)


def _migrate(conn) -> None:
    """轻量迁移：已有库缺列时补列（CREATE TABLE IF NOT EXISTS 不会改动旧表）。"""
    emr_cols = {r["name"] for r in conn.execute("PRAGMA table_info(emr_record)").fetchall()}
    for col, ddl in {
        "herbs_text": "TEXT NOT NULL DEFAULT ''",
        "prescription_json": "TEXT NOT NULL DEFAULT '{}'",
        "diagnosis": "TEXT NOT NULL DEFAULT ''",
        "disposal": "TEXT NOT NULL DEFAULT ''",
        "past_history": "TEXT NOT NULL DEFAULT ''",
        "family_history": "TEXT NOT NULL DEFAULT ''",
        "vital_signs": "TEXT NOT NULL DEFAULT ''",
        "physical_exam": "TEXT NOT NULL DEFAULT ''",
        "specialty_exam": "TEXT NOT NULL DEFAULT ''",
        "tcm_four_diagnosis": "TEXT NOT NULL DEFAULT ''",
        "syndrome_basis": "TEXT NOT NULL DEFAULT ''",
        "auxiliary_exam": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if col not in emr_cols:
            conn.execute(f"ALTER TABLE emr_record ADD COLUMN {col} {ddl}")

    pc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(preconsultation)").fetchall()}
    for col, ddl in {
        "patient_name": "TEXT NOT NULL DEFAULT ''",
        "patient_sex": "TEXT NOT NULL DEFAULT ''",
        "patient_age": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if col not in pc_cols:
            conn.execute(f"ALTER TABLE preconsultation ADD COLUMN {col} {ddl}")


def init_db() -> None:
    global _initialized
    with _init_lock:
        if _initialized:
            return
        with db() as conn:
            conn.executescript(SCHEMA)
            _migrate(conn)
            # 默认医生账号（幂等）
            if not conn.execute("SELECT 1 FROM doctor WHERE name = ?", (config.DEFAULT_DOCTOR_USERNAME,)).fetchone():
                conn.execute(
                    "INSERT INTO doctor (name, dept, password_hash) VALUES (?, ?, ?)",
                    (config.DEFAULT_DOCTOR_USERNAME, "呼吸内科", hash_password(config.DEFAULT_DOCTOR_PASSWORD)),
                )
        _initialized = True


# ---------------- 简单 JWT（HS256，无第三方依赖） ----------------

def _b64url(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    import base64

    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def create_token(payload: dict, expire_minutes: int | None = None) -> str:
    exp = datetime.now() + timedelta(minutes=expire_minutes or config.JWT_EXPIRE_MINUTES)
    body = {**payload, "exp": int(exp.timestamp())}
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body_s = _b64url(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode())
    sig = hmac.new(config.JWT_SECRET.encode(), f"{header}.{body_s}".encode(), hashlib.sha256).digest()
    return f"{header}.{body_s}.{_b64url(sig)}"


def decode_token(token: str) -> dict:
    try:
        header, body_s, sig = token.split(".")
    except ValueError:
        raise ValueError("token 格式错误")
    expect = hmac.new(config.JWT_SECRET.encode(), f"{header}.{body_s}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expect, _b64url_decode(sig)):
        raise ValueError("token 签名无效")
    payload = json.loads(_b64url_decode(body_s))
    if payload.get("exp", 0) < datetime.now().timestamp():
        raise ValueError("token 已过期")
    return payload
