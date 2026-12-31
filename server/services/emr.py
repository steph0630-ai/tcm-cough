import json

from core.response import ApiError
from db import models
from engines import prescription
from services import preconsult

FIELDS = ("syndrome", "symptom", "treatment", "formula", "herbs", "prescription")
ACTIONS = ("adopt", "modify", "reject")


def adopt(doctor_id: int, preconsult_id: str, items: list[dict]) -> dict:
    """医生提交采纳/修改/驳回：写 adoption_log、置 archived、生成结构化病历（同一事务）。"""
    if not items:
        raise ApiError("提交内容不能为空")

    with models.db() as conn:
        row = conn.execute(
            "SELECT id, status, raw_text, ai_result_json FROM preconsultation WHERE id = ?", (preconsult_id,)
        ).fetchone()
        if not row:
            raise ApiError("预问诊单不存在", code=404, status_code=404)
        if row["status"] == "pending":
            raise ApiError("请先调取预问诊单（待接诊 → 已接诊）后再提交审核结果", code=409, status_code=409)
        if row["status"] == "archived":
            raise ApiError("该预问诊单已归档，不能重复提交", code=409, status_code=409)

        ai = json.loads(row["ai_result_json"] or "{}")
        cleaned = []
        for it in items:
            field = it.get("field")
            action = it.get("action")
            if field not in FIELDS:
                raise ApiError(f"不支持的审核字段: {field}")
            if action not in ACTIONS:
                raise ApiError(f"不支持的审核动作: {action}")
            before = str(it.get("before") or "")
            after = str(it.get("after") or "")
            payload = it.get("payload") if isinstance(it.get("payload"), dict) else None
            if action == "adopt":
                after = before  # 直接采纳：before = after
            elif action == "modify":
                # before 可为空（医生未引用 AI 建议、自行填写时），只要求 after 有内容且确有差异
                if not after or before == after:
                    raise ApiError("修改操作需提供不同的 before / after")
            elif action == "reject":
                after = ""
                payload = None
            # 方药建议：落库前再跑一次用药安全校验（硬闸门，配伍禁忌/剂量越界/妊娠禁用一律拦截）
            if field == "prescription" and action in ("adopt", "modify") and payload and payload.get("items"):
                payload = _recheck_prescription(payload, ai)
            cleaned.append({"field": field, "action": action, "before": before, "after": after, "payload": payload})

        ts = models.now()
        for c in cleaned:
            conn.execute(
                "INSERT INTO adoption_log (preconsult_id, doctor_id, field, action, before, after, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (preconsult_id, doctor_id, c["field"], c["action"], c["before"], c["after"], ts),
            )

        preconsult.change_status(conn, preconsult_id, "archived")
        emr_id = _create_emr_from_ai(conn, preconsult_id, doctor_id, row["raw_text"], ai, cleaned, ts)

    return {"preconsult_id": preconsult_id, "status": "archived", "adoption_count": len(cleaned), "emr_id": emr_id}


def _recheck_prescription(payload: dict, ai: dict) -> dict:
    """对医生确认/修改后的方药再做一次安全校验；有 error 级问题直接拒绝提交。"""
    top = (ai.get("top") or [{}])[0]
    # 医生可能引用的是 Top-2/Top-3 证型的方药，优先用处方自带的寒热方向
    direction = payload.get("direction") or (top.get("prescription") or {}).get("direction")
    res = prescription.validate(payload["items"], direction=direction, flags=ai.get("flags") or [])
    errors = [w["message"] for w in res["warnings"] if w["level"] == "error"]
    if errors:
        raise ApiError("方药建议存在用药安全问题，无法提交：" + "；".join(errors), code=422, status_code=422)
    return {
        "formula": payload.get("formula") or (top.get("prescription") or {}).get("formula", ""),
        "items": res["items"],
        "warnings": res["warnings"],
        "summary": "、".join(
            f"{i['herb']}{i['dose']}{i['unit']}" for i in res["items"] if i.get("dose") is not None
        ),
    }


def _create_emr_from_ai(conn, preconsult_id: str, doctor_id: int, raw_text: str, ai: dict,
                        items: list[dict], ts: str) -> int:
    top = (ai.get("top") or [{}])[0]
    ai_rx = top.get("prescription") or {}
    final = {
        "syndrome": top.get("syndrome", ""),
        "treatment": top.get("treatment", ""),
        "formula": top.get("formula", ""),
    }
    herbs_text = ""
    rx_json = "{}"
    if ai_rx:
        herbs_text = ai_rx.get("summary", "")
        rx_json = json.dumps(
            {"formula": ai_rx.get("formula", ""), "items": ai_rx.get("items", []),
             "warnings": ai_rx.get("warnings", []), "summary": herbs_text},
            ensure_ascii=False,
        )
    for it in items:
        if it["field"] in final:
            if it["action"] == "reject":
                final[it["field"]] = ""
            else:
                final[it["field"]] = it["after"]
        if it["field"] == "prescription":
            if it["action"] == "reject":
                herbs_text, rx_json = "", "{}"
            elif it.get("payload"):
                herbs_text = it["payload"].get("summary", "")
                rx_json = json.dumps(it["payload"], ensure_ascii=False)
            else:
                herbs_text = it["after"]

    tongue_pulse = "、".join(
        e["symptom"] for e in top.get("evidence", []) if e.get("type") == "舌脉"
    )
    cur = conn.execute(
        "INSERT INTO emr_record (preconsult_id, doctor_id, chief_complaint, present_illness, tongue_pulse,"
        " final_syndrome, treatment, formula, diagnosis, disposal, herbs_text, prescription_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            preconsult_id,
            doctor_id,
            raw_text[:200],
            raw_text,
            tongue_pulse,
            final["syndrome"],
            final["treatment"],
            final["formula"],
            "",
            "",
            herbs_text,
            rx_json,
            ts,
        ),
    )
    return cur.lastrowid


def upsert_emr(doctor_id: int, payload: dict) -> dict:
    """医生站手动新建/补充病历。已存在则只更新本次提供的字段。"""
    preconsult_id = payload.get("preconsult_id")
    if not preconsult_id:
        raise ApiError("缺少 preconsult_id")
    payload = dict(payload)
    if isinstance(payload.get("prescription_json"), dict):
        payload["prescription_json"] = json.dumps(payload["prescription_json"], ensure_ascii=False)
    with models.db() as conn:
        pc = conn.execute("SELECT id FROM preconsultation WHERE id = ?", (preconsult_id,)).fetchone()
        if not pc:
            raise ApiError("预问诊单不存在", code=404, status_code=404)
        row = conn.execute("SELECT * FROM emr_record WHERE preconsult_id = ?", (preconsult_id,)).fetchone()
        editable = (
            "chief_complaint", "present_illness", "tongue_pulse", "final_syndrome",
            "treatment", "formula", "diagnosis", "disposal", "herbs_text", "prescription_json",
        )
        if row:
            sets = [f"{k} = ?" for k in editable if payload.get(k) is not None]
            if sets:
                vals = [payload[k] for k in editable if payload.get(k) is not None]
                conn.execute(
                    f"UPDATE emr_record SET {', '.join(sets)} WHERE id = ?",
                    (*vals, row["id"]),
                )
            emr_id = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO emr_record (preconsult_id, doctor_id, chief_complaint, present_illness, tongue_pulse,"
                " final_syndrome, treatment, formula, diagnosis, disposal, herbs_text, prescription_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    preconsult_id,
                    doctor_id,
                    payload.get("chief_complaint", ""),
                    payload.get("present_illness", ""),
                    payload.get("tongue_pulse", ""),
                    payload.get("final_syndrome", ""),
                    payload.get("treatment", ""),
                    payload.get("formula", ""),
                    payload.get("diagnosis", ""),
                    payload.get("disposal", ""),
                    payload.get("herbs_text", ""),
                    payload.get("prescription_json", "{}"),
                    models.now(),
                ),
            )
            emr_id = cur.lastrowid
        data = dict(conn.execute("SELECT * FROM emr_record WHERE id = ?", (emr_id,)).fetchone())
    return data


def get_emr(emr_id: int) -> dict:
    with models.db() as conn:
        row = conn.execute("SELECT * FROM emr_record WHERE id = ?", (emr_id,)).fetchone()
    if not row:
        raise ApiError("病历不存在", code=404, status_code=404)
    return dict(row)
