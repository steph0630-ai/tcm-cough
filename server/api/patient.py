from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel, Field

from core.response import ApiError, ok
from engines import tongue as tongue_engine
from services import diagnose as diagnose_service
from services import multimodal, preconsult

router = APIRouter(prefix="/api/v1", tags=["patient"])


class DiagnoseReq(BaseModel):
    text: str = Field(default="", max_length=2000)
    use_llm: bool = True
    pregnant: bool = False


class PreconsultReq(BaseModel):
    text: str = Field(default="", max_length=2000)
    device_id: str = Field(default="anonymous", max_length=128)
    audio_id: str | None = None
    tongue_id: str | None = None
    use_llm: bool = True
    pregnant: bool = False
    name: str = Field(default="", max_length=32)
    sex: str = Field(default="", max_length=8)
    age: str | int = ""


@router.post("/diagnose")
def diagnose(req: DiagnoseReq):
    if not req.text.strip():
        raise ApiError("症状描述不能为空")
    flags = ["pregnant"] if req.pregnant else []
    return ok(diagnose_service.diagnose(req.text, use_llm=req.use_llm, flags=flags))


@router.post("/preconsult")
def create_preconsult(req: PreconsultReq):
    flags = ["pregnant"] if req.pregnant else []
    data = preconsult.create(
        req.device_id, req.text, req.audio_id, req.tongue_id, req.use_llm, flags,
        name=req.name, sex=req.sex, age=req.age,
    )
    return ok(data, message="请立即转诊" if data.get("blocked") else "ok")


@router.get("/preconsult/{code}")
def get_preconsult(code: str):
    if not (code.isdigit() and len(code) == 6):
        raise ApiError("单号应为 6 位数字")
    return ok(preconsult.get_by_code(code))


@router.post("/asr")
async def asr(file: UploadFile = File(...)):
    if not file.filename:
        raise ApiError("缺少音频文件")
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise ApiError("音频文件过大（不超过 20MB）")
    audio_id, path = multimodal.save_upload(file.filename, data, "asr")
    res = multimodal.transcribe(path)
    res["audio_id"] = audio_id
    return ok(res)


@router.post("/tongue")
async def tongue(file: UploadFile = File(...)):
    if not file.filename:
        raise ApiError("缺少舌象图片")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise ApiError("图片文件过大（不超过 10MB）")
    tongue_id, path = multimodal.save_upload(file.filename, data, "tongue")
    res = tongue_engine.infer(path)
    res["tongue_id"] = tongue_id
    return ok(res)
