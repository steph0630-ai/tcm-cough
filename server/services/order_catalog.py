"""医嘱字典库：检查 / 检验 / 西药 / 中药（中成药）四类常用项目。

数据来自 data/orders.json，由医生站「开医嘱」搜索调用：
- 输入关键字即查库（支持空格分词、按名称/别名/用法/类型匹配）
- 同名项目全局去重，点击结果自动写入电子病历「处置」
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "orders.json"
ORDER_TYPES = ("检查", "检验", "西药", "中药")
_TYPE_RANK = {t: i for i, t in enumerate(ORDER_TYPES)}


@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    items, seen = [], set()
    for it in raw.get("items", []):
        name = (it.get("name") or "").strip()
        typ = it.get("type") or ""
        if not name or typ not in _TYPE_RANK or name in seen:
            continue
        seen.add(name)
        items.append(
            {
                "id": it.get("id") or f"o-{len(items)}",
                "type": typ,
                "name": name,
                "detail": (it.get("detail") or "").strip(),
                "kw": (it.get("kw") or "").strip(),
            }
        )
    return tuple(items)


def list_orders() -> list[dict]:
    """全量医嘱字典（供医生站进入工作台时一次拉取，本地即时搜索）。"""
    return [dict(x) for x in _load()]


def _score(item: dict, tokens: list[str]) -> int:
    name = item["name"].lower()
    kw = item["kw"].lower()
    detail = item["detail"].lower()
    typ = item["type"]
    total = 0
    for t in tokens:
        if t == name:
            total += 100
        elif name.startswith(t):
            total += 50
        elif t in name:
            total += 30
        elif t in kw:
            total += 15
        elif t in detail:
            total += 8
        elif t == typ or t in typ:
            total += 5
        else:
            return -1
    return total


def search(kw: str = "", order_type: str | None = None, limit: int = 30) -> list[dict]:
    """按关键字查库。多词用空格分隔（须全部命中）；按匹配度、类型固定顺序排序。"""
    items = _load()
    if order_type:
        items = [x for x in items if x["type"] == order_type]
    tokens = [t for t in (kw or "").lower().replace("，", " ").replace(",", " ").split() if t]
    if not tokens:
        return [dict(x) for x in items[:limit]]
    hits = []
    for it in items:
        s = _score(it, tokens)
        if s >= 0:
            hits.append((s, _TYPE_RANK.get(it["type"], 9), it))
    hits.sort(key=lambda x: (-x[0], x[1], len(x[2]["name"])))
    return [dict(it) for _, _, it in hits[:limit]]
