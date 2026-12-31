import json

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from core.response import ApiError, ok
from core.security import get_current_doctor
from db import models
from engines import prescription as prescription_engine
from services import emr, order_catalog, preconsult
from services.preconsult import STATUSES

router = APIRouter(prefix="/api/v1/doctor", tags=["doctor"])


class LoginReq(BaseModel):
    name: str
    password: str


class AdoptItem(BaseModel):
    field: str
    action: str
    before: str = ""
    after: str = ""
    # 方药建议的结构化内容（医生确认/修改后的药味与剂量），仅用于写入病历，不入采纳日志
    payload: dict | None = None


class AdoptReq(BaseModel):
    items: list[AdoptItem] = Field(min_length=1)


class EmrReq(BaseModel):
    preconsult_id: str
    chief_complaint: str | None = None
    present_illness: str | None = None
    past_history: str | None = None
    family_history: str | None = None
    vital_signs: str | None = None
    physical_exam: str | None = None
    specialty_exam: str | None = None
    tcm_four_diagnosis: str | None = None
    syndrome_basis: str | None = None
    auxiliary_exam: str | None = None
    tongue_pulse: str | None = None
    final_syndrome: str | None = None
    treatment: str | None = None
    formula: str | None = None
    diagnosis: str | None = None
    disposal: str | None = None
    herbs_text: str | None = None
    prescription_json: dict | None = None


@router.post("/login")
def login(req: LoginReq):
    with models.db() as conn:
        row = conn.execute("SELECT * FROM doctor WHERE name = ?", (req.name.strip(),)).fetchone()
    if not row or not models.verify_password(req.password, row["password_hash"]):
        raise ApiError("账号或密码错误", code=401, status_code=401)
    token = models.create_token({"sub": row["id"], "name": row["name"]})
    return ok({"token": token, "token_type": "Bearer", "doctor": {"id": row["id"], "name": row["name"], "dept": row["dept"]}})


@router.get("/preconsults")
def list_preconsults(status: str | None = Query(default=None), doctor: dict = Depends(get_current_doctor)):
    if status and status not in STATUSES:
        raise ApiError(f"status 仅支持: {', '.join(STATUSES)}")
    sql = (
        "SELECT p.id, p.code, p.patient_id, p.patient_name, p.patient_sex, p.patient_age,"
        " p.raw_text, p.status, p.created_at, p.ai_result_json"
        " FROM preconsultation p"
    )
    params: tuple = ()
    if status:
        sql += " WHERE p.status = ?"
        params = (status,)
    sql += " ORDER BY p.created_at DESC, p.id DESC LIMIT 200"
    with models.db() as conn:
        rows = conn.execute(sql, params).fetchall()
    items = []
    for r in rows:
        ai = json.loads(r["ai_result_json"] or "{}")
        top = (ai.get("top") or [{}])[0]
        items.append(
            {
                "id": r["id"],
                "code": r["code"],
                "patient_id": r["patient_id"],
                "patient_name": r["patient_name"],
                "patient_sex": r["patient_sex"],
                "patient_age": r["patient_age"],
                "raw_text": r["raw_text"],
                "status": r["status"],
                "created_at": r["created_at"],
                "top1_syndrome": top.get("syndrome", ""),
                "top1_score": top.get("score", 0.0),
            }
        )
    return ok({"total": len(items), "items": items})


@router.get("/preconsult/{preconsult_id}")
def get_preconsult_detail(preconsult_id: str, doctor: dict = Depends(get_current_doctor)):
    with models.db() as conn:
        row = conn.execute("SELECT * FROM preconsultation WHERE id = ?", (preconsult_id,)).fetchone()
        if not row:
            raise ApiError("预问诊单不存在", code=404, status_code=404)
        # 医生调取即进入「已接诊」
        if row["status"] == "pending":
            preconsult.change_status(conn, preconsult_id, "accepted")
            status = "accepted"
        else:
            status = row["status"]
        logs = conn.execute(
            "SELECT id, field, action, before, after, created_at FROM adoption_log WHERE preconsult_id = ? ORDER BY id",
            (preconsult_id,),
        ).fetchall()
        emr_row = conn.execute("SELECT id FROM emr_record WHERE preconsult_id = ?", (preconsult_id,)).fetchone()
    return ok(
        {
            "id": row["id"],
            "code": row["code"],
            "patient_id": row["patient_id"],
            "patient_name": row["patient_name"],
            "patient_sex": row["patient_sex"],
            "patient_age": row["patient_age"],
            "raw_text": row["raw_text"],
            "status": status,
            "created_at": row["created_at"],
            "matched": json.loads(row["matched_json"] or "[]"),
            "ai_result": json.loads(row["ai_result_json"] or "{}"),
            "adoption_logs": [dict(x) for x in logs],
            "emr_id": emr_row["id"] if emr_row else None,
        }
    )


@router.post("/preconsult/{preconsult_id}/adopt")
def adopt(preconsult_id: str, req: AdoptReq, doctor: dict = Depends(get_current_doctor)):
    data = emr.adopt(doctor["id"], preconsult_id, [i.model_dump() for i in req.items])
    return ok(data)


@router.post("/emr")
def create_or_update_emr(req: EmrReq, doctor: dict = Depends(get_current_doctor)):
    return ok(emr.upsert_emr(doctor["id"], req.model_dump()))


@router.get("/emr/{emr_id}")
def get_emr(emr_id: int, doctor: dict = Depends(get_current_doctor)):
    return ok(emr.get_emr(emr_id))


@router.get("/orders")
def list_orders(
    kw: str | None = Query(default=None, description="关键字（名称/别名/用法/类型，空格分词）"),
    type: str | None = Query(default=None, description="检查 / 检验 / 西药 / 中药"),
    limit: int = Query(default=30, ge=1, le=200),
    doctor: dict = Depends(get_current_doctor),
):
    """医嘱字典库查询：检查 / 检验 / 西药 / 中药（中成药）。"""
    if type and type not in order_catalog.ORDER_TYPES:
        raise ApiError(f"type 仅支持: {', '.join(order_catalog.ORDER_TYPES)}")
    items = order_catalog.search(kw or "", type, limit)
    return ok({"total": len(order_catalog.list_orders()), "count": len(items), "types": list(order_catalog.ORDER_TYPES), "items": items})


@router.get("/herbs")
def list_herbs(doctor: dict = Depends(get_current_doctor)):
    """药材库（医生站手工加药时的可选项，含性味与药典常用量）。"""
    return ok({"items": prescription_engine.list_herbs()})


@router.get("/stats/adoption")
def adoption_stats(doctor: dict = Depends(get_current_doctor)):
    """论文指标：采纳率 / 修改率 / 驳回率（来自真实审核行为 adoption_log）。"""
    with models.db() as conn:
        rows = conn.execute(
            "SELECT action, COUNT(*) AS c FROM adoption_log GROUP BY action"
        ).fetchall()
    counts = {"adopt": 0, "modify": 0, "reject": 0}
    for r in rows:
        if r["action"] in counts:
            counts[r["action"]] = r["c"]
    total = sum(counts.values())
    rates = {k: round(v / total, 4) if total else 0.0 for k, v in counts.items()}
    return ok({"total_suggestions": total, "counts": counts, "rates": rates})
