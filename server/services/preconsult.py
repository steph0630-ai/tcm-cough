import json
import random
from datetime import datetime

from core.response import ApiError
from db import models
from engines.risk import check_risk
from services import diagnose as diagnose_service

STATUSES = ("pending", "accepted", "archived")
TRANSITIONS = {"pending": {"accepted"}, "accepted": {"archived"}, "archived": set()}


def _gen_code(conn) -> str:
    for _ in range(30):
        code = f"{random.randint(0, 999999):06d}"
        if not conn.execute("SELECT 1 FROM preconsultation WHERE code = ?", (code,)).fetchone():
            return code
    raise ApiError("单号生成失败，请重试", code=500, status_code=500)


def _gen_id(conn) -> str:
    prefix = datetime.now().strftime("%Y%m%d")
    seq = conn.execute(
        "SELECT COUNT(*) AS c FROM preconsultation WHERE id LIKE ?", (prefix + "%",)
    ).fetchone()["c"]
    for i in range(seq + 1, seq + 1000):
        pid = f"{prefix}{i:03d}"
        if not conn.execute("SELECT 1 FROM preconsultation WHERE id = ?", (pid,)).fetchone():
            return pid
    raise ApiError("预问诊单号生成失败，请重试", code=500, status_code=500)


def create(device_id: str, text: str, audio_id: str | None = None, tongue_id: str | None = None,
           use_llm: bool = True, flags: list[str] | None = None,
           name: str = "", sex: str = "", age: str = "") -> dict:
    text = (text or "").strip()
    if not text:
        raise ApiError("症状描述不能为空")
    if len(text) > 2000:
        raise ApiError("症状描述过长（不超过 2000 字）")
    name, sex, age = (name or "").strip()[:32], (sex or "").strip()[:8], str(age or "").strip()[:16]

    # 风险闸门先行：命中直接返回转诊提示，不生成预问诊单（不落库）
    gate = check_risk(text)
    if gate["blocked"]:
        return {
            "blocked": True,
            "risk_reason": gate["reason"],
            "advice": gate["advice"],
            "preconsult_id": None,
            "code": None,
            "matched": [],
            "unmatched": [],
            "top": [],
            "disclaimer": gate["disclaimer"],
        }

    result = diagnose_service.diagnose(text, use_llm=use_llm, flags=flags)

    with models.db() as conn:
        row = conn.execute("SELECT id FROM patient WHERE device_id = ?", (device_id,)).fetchone()
        if row:
            patient_id = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO patient (device_id, created_at) VALUES (?, ?)", (device_id, models.now())
            )
            patient_id = cur.lastrowid
        pid = _gen_id(conn)
        code = _gen_code(conn)
        conn.execute(
            "INSERT INTO preconsultation (id, code, patient_id, patient_name, patient_sex, patient_age,"
            " raw_text, matched_json, ai_result_json, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                pid,
                code,
                patient_id,
                name,
                sex,
                age,
                text,
                json.dumps(result["matched"], ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
                models.now(),
            ),
        )

    return {
        "blocked": False,
        "preconsult_id": pid,
        "code": code,
        "qr_text": f"TCMCOUGH:{code}",
        "matched": result["matched"],
        "unmatched": result["unmatched"],
        "top": result["top"],
        "conflicts": result["conflicts"],
        "llm_used": result["llm_used"],
        "disclaimer": result["disclaimer"],
    }


def get_by_code(code: str) -> dict:
    with models.db() as conn:
        row = conn.execute(
            "SELECT id, code, raw_text, matched_json, ai_result_json, status, created_at"
            " FROM preconsultation WHERE code = ?",
            (code,),
        ).fetchone()
    if not row:
        raise ApiError("预问诊单不存在", code=404, status_code=404)
    return {
        "preconsult_id": row["id"],
        "code": row["code"],
        "status": row["status"],
        "matched": json.loads(row["matched_json"]),
        "created_at": row["created_at"],
    }


def change_status(conn, preconsult_id: str, new_status: str) -> None:
    row = conn.execute("SELECT status FROM preconsultation WHERE id = ?", (preconsult_id,)).fetchone()
    if not row:
        raise ApiError("预问诊单不存在", code=404, status_code=404)
    if new_status != row["status"] and new_status not in TRANSITIONS[row["status"]]:
        raise ApiError(f"状态不允许从 {row['status']} 变为 {new_status}", code=409, status_code=409)
    if new_status != row["status"]:
        conn.execute("UPDATE preconsultation SET status = ? WHERE id = ?", (new_status, preconsult_id))
