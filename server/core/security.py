from fastapi import Header

from core.response import ApiError
from db import models


def get_current_doctor(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError("未登录或缺少凭证", code=401, status_code=401)
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = models.decode_token(token)
    except ValueError as e:
        raise ApiError(f"登录凭证无效: {e}", code=401, status_code=401)
    with models.db() as conn:
        row = conn.execute("SELECT id, name, dept FROM doctor WHERE id = ?", (payload.get("sub"),)).fetchone()
    if not row:
        raise ApiError("医生账号不存在", code=401, status_code=401)
    return dict(row)
