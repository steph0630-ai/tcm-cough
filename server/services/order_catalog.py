"""医嘱字典库：检查 / 检验 / 西药 / 中药（中成药 + 单味饮片）四类常用项目。

数据来自：
- data/orders.json：检查 / 检验 / 西药 / 中成药
- data/herbs.json：单味中药饮片（与知识图谱共用同一份药材库，含药典用量、煎服法、毒性/妊娠提示）

由医生站「开医嘱」搜索调用：
- 输入关键字即查库（支持空格分词、按名称/别名/功效/类型匹配）
- 同名项目全局去重，点击结果自填用法后写入电子病历「处置」
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "orders.json"
HERBS_FILE = Path(__file__).resolve().parent.parent / "data" / "herbs.json"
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
    # 单味中药饮片：直接复用知识图谱药材库（data/herbs.json），可单开一味
    if HERBS_FILE.exists():
        herbs = (json.loads(HERBS_FILE.read_text(encoding="utf-8")) or {}).get("herbs", {})
        for key, h in herbs.items():
            name = (key or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            pharm = (h.get("pharm") or "").strip()
            dmin, dmax, unit = h.get("dose_min"), h.get("dose_max"), h.get("unit") or "g"
            dose_txt = f"{dmin}~{dmax}{unit}" if dmin and dmax else ""
            decoction = (h.get("decoction") or "").strip()
            note = (h.get("note") or "").strip()
            preg = (h.get("pregnancy") or "").strip()
            hint_bits = []
            if dose_txt:
                hint_bits.append(f"药典用量 {dose_txt}")
            if pharm and pharm != name:
                hint_bits.append(f"药典名 {pharm}")
            if decoction:
                hint_bits.append(decoction)
            if note:
                hint_bits.append(note)
            if preg:
                hint_bits.append(f"妊娠{preg}")
            items.append(
                {
                    "id": f"herb-{name}",
                    "type": "中药",
                    "name": name,
                    "detail": "",
                    "herb": True,
                    "dose_min": dmin,
                    "dose_max": dmax,
                    "unit": unit,
                    "hint": "；".join(hint_bits),
                    "kw": " ".join(
                        dict.fromkeys(
                            x
                            for x in [
                                name,
                                pharm,
                                (h.get("category") or "").strip(),
                                (h.get("effect") or "").strip(),
                                decoction,
                                note,
                                "饮片 中药 草药 单味",
                            ]
                            if x
                        )
                    ),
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
