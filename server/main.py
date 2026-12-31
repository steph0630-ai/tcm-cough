import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

# 允许以 `uvicorn main:app` 在 server/ 目录下启动，也允许 `python server/main.py`
sys.path.insert(0, str(Path(__file__).resolve().parent))

from api import doctor, patient  # noqa: E402
from core.response import (  # noqa: E402
    ApiError,
    api_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from db import models  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    models.init_db()
    yield


app = FastAPI(title="中医咳嗽智能诊疗系统 API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发/演示环境放开；上线请收敛为医生站域名
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)

app.include_router(patient.router)
app.include_router(doctor.router)


@app.get("/api/v1/health")
def health():
    return {"code": 0, "message": "ok", "data": {"status": "up"}}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
