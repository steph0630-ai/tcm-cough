import json
import time
from datetime import datetime
from typing import Any

import httpx

from core import config


def _log(entry: dict) -> None:
    try:
        with open(config.LOG_DIR / "llm.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def chat(messages: list[dict], temperature: float = 0.0, max_tokens: int = 512) -> str | None:
    """统一 LLM 客户端：OpenAI 兼容 /chat/completions，超时重试 + 全量日志。
    未配置 API Key 或全部重试失败时返回 None，由调用方降级处理。"""
    if not config.LLM_ENABLED or not config.LLM_API_KEY:
        return None
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
    last_err = None
    for attempt in range(config.LLM_MAX_RETRIES + 1):
        start = time.perf_counter()
        entry: dict[str, Any] = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "model": config.LLM_MODEL,
            "attempt": attempt,
            "messages": messages,
        }
        try:
            with httpx.Client(timeout=config.LLM_TIMEOUT) as client:
                resp = client.post(url, headers=headers, json=payload)
            entry["status"] = resp.status_code
            entry["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
            if resp.status_code == 200:
                body = resp.json()
                content = body["choices"][0]["message"]["content"] or ""
                entry["response"] = content
                entry["usage"] = body.get("usage")
                _log(entry)
                return content
            entry["error"] = resp.text[:500]
            _log(entry)
            last_err = f"HTTP {resp.status_code}"
            if resp.status_code in (400, 401, 403):
                break  # 认证/参数错误不重试
        except Exception as e:  # noqa: BLE001
            entry["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
            entry["error"] = f"{type(e).__name__}: {e}"
            _log(entry)
            last_err = str(e)
        time.sleep(0.5 * (attempt + 1))
    _ = last_err
    return None
