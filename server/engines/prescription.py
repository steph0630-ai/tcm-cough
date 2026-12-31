"""治法方药生成与用药安全校验（证—法—方—药 四级链路的最后一环）。

全程纯规则、可复现：方剂模板来自教材，逐药剂量与用量上限来自《中国药典》，
禁忌来自十八反十九畏与妊娠用药提示。**任何药味与剂量都不由 LLM 生成**。
"""

import json
from functools import lru_cache

from core import config
from engines.kg import get_kg

COLD_NATURES = {"寒", "微寒", "凉"}
WARM_NATURES = {"温", "微温", "热"}
NATURE_MISMATCH_THRESHOLD = 0.4

PRESCRIPTION_DISCLAIMER = (
    "方药建议依据教材证型—方剂对应关系生成，剂量为成人一日饮片量，仅供执业医师参考，"
    "不构成处方；具体用药须由医师辨证加减并核定剂量。"
)


@lru_cache(maxsize=1)
def _data() -> dict:
    herbs_raw = json.loads((config.DATA_DIR / "herbs.json").read_text(encoding="utf-8"))
    formulas_raw = json.loads((config.DATA_DIR / "formulas.json").read_text(encoding="utf-8"))
    herbs = herbs_raw["herbs"]
    formulas = formulas_raw["formulas"]

    family_of = {}
    for family, members in herbs_raw["families"].items():
        for m in members:
            family_of[m] = family

    # 启动即校验：证型必须与知识图谱一一对应，模板引用的药味必须已收录（防止药名写错）
    kg_ids = {s["id"] for s in get_kg().syndromes}
    if set(formulas) != kg_ids:
        raise ValueError(f"formulas.json 与 kg.json 证型不一致: {set(formulas) ^ kg_ids}")
    for sid, f in formulas.items():
        for c in f["composition"]:
            if c["herb"] not in herbs:
                raise ValueError(f"方剂 {sid} 引用了未收录药材: {c['herb']}")
        for mod in f.get("modifications", []):
            if mod["add"]["herb"] not in herbs:
                raise ValueError(f"加减规则引用了未收录药材: {mod['add']['herb']}")

    return {
        "herbs": herbs,
        "family_of": family_of,
        "incompatible": herbs_raw["incompatible"],
        "formulas": formulas,
    }


def _canonical(name: str) -> str:
    """药味 -> 配伍禁忌归属（如 象贝 -> 贝母、天花粉 -> 瓜蒌、杏仁 -> 苦杏仁）。"""
    return _data()["family_of"].get(name, name)


def _warn(level: str, code: str, message: str) -> dict:
    return {"level": level, "code": code, "message": message}


def check_compatibility(names: list[str]) -> list[dict]:
    """十八反、十九畏：同一方内同时出现反畏药对即违规（硬规则）。"""
    data = _data()
    seen = {_canonical(n) for n in names}
    hits = []
    for rule in data["incompatible"]:
        a, b = _canonical(rule["a"]), _canonical(rule["b"])
        if a in seen and b in seen:
            hits.append(
                {
                    "type": rule["type"],
                    "rule": rule["rule"],
                    "pair": [rule["a"], rule["b"]],
                    "message": f"配伍禁忌（{rule['type']}）：{rule['rule']}（{rule['a']} × {rule['b']}）",
                }
            )
    return hits


def _nature_profile(items: list[dict]) -> dict:
    warm = sum(1 for i in items if i.get("nature") in WARM_NATURES)
    cold = sum(1 for i in items if i.get("nature") in COLD_NATURES)
    neutral = len(items) - warm - cold
    pole = warm + cold
    return {
        "warm": warm,
        "cold": cold,
        "neutral": neutral,
        "warm_ratio": round(warm / pole, 4) if pole else 0.0,
        "cold_ratio": round(cold / pole, 4) if pole else 0.0,
    }


def validate(items: list[dict], direction: str | None = None, flags: list[str] | None = None) -> dict:
    """逐味药补全药性、校验剂量/妊娠/配伍，并做药证一致性（寒热方向）校验。

    items 元素只需 {"herb": 药名, "dose": 数值}，可选 role/unit；返回补全后的 items 与 warnings。
    """
    data = _data()
    herbs = data["herbs"]
    flags = set(flags or [])
    out_items: list[dict] = []
    warnings: list[dict] = []

    for raw in items:
        name = str(raw.get("herb") or "").strip()
        herb = herbs.get(name)
        item = dict(raw)
        item["herb"] = name
        if not herb:
            item["alert"] = "error"
            warnings.append(_warn("error", "unknown_herb", f"未收录药味：{name}（无法校验剂量与禁忌）"))
            out_items.append(item)
            continue
        item.setdefault("pharm", herb["pharm"])
        item.setdefault("unit", herb["unit"])
        item.setdefault("role", "—")
        item["nature"] = herb["nature"]
        item["flavor"] = herb["flavor"]
        item["meridian"] = herb["meridian"]
        item["dose_min"] = herb["dose_min"]
        item["dose_max"] = herb["dose_max"]
        item["dose_source"] = herb["dose_source"]
        item["decoction"] = herb.get("decoction", "")
        item["effect"] = herb.get("effect", "")
        item["alert"] = ""

        dose = _to_float(item.get("dose"))
        if dose is None:
            item["alert"] = "error"
            warnings.append(_warn("error", "dose_missing", f"{name} 缺少可用剂量"))
        elif dose > herb["dose_max"]:
            item["alert"] = "error"
            warnings.append(
                _warn(
                    "error",
                    "dose_exceed",
                    f"{name} {dose:g}{herb['unit']} 超过用量上限 {herb['dose_max']}{herb['unit']}（{herb['dose_source']}）",
                )
            )
        elif dose < herb["dose_min"]:
            item["alert"] = "warn"
            warnings.append(
                _warn(
                    "warn",
                    "dose_below",
                    f"{name} {dose:g}{herb['unit']} 低于常用量下限 {herb['dose_min']}{herb['unit']}",
                )
            )

        if "pregnant" in flags and herb.get("pregnancy"):
            if herb["pregnancy"] == "禁用":
                item["alert"] = "error"
                warnings.append(_warn("error", "pregnancy", f"妊娠禁忌：{name} 孕妇禁用"))
            else:
                item["alert"] = item["alert"] or "warn"
                warnings.append(_warn("warn", "pregnancy", f"妊娠用药提示：{name} 孕妇慎用"))
        out_items.append(item)

    # 配伍禁忌：命中药对内的药味统一标红（error）
    compat = check_compatibility([i["herb"] for i in out_items])
    for hit in compat:
        warnings.append(_warn("error", "compat", hit["message"]))
        involved = {_canonical(hit["pair"][0]), _canonical(hit["pair"][1])}
        for i in out_items:
            if _canonical(i["herb"]) in involved:
                i["alert"] = "error"

    nature = _nature_profile([i for i in out_items if i.get("nature")])
    if direction == "寒" and nature["warm_ratio"] > NATURE_MISMATCH_THRESHOLD:
        warnings.append(
            _warn(
                "warn",
                "nature_mismatch",
                f"药证方向提示：本例治法属清热（寒），方中温性药占比 {nature['warm_ratio']:.0%}，请复核药证是否相符",
            )
        )
    elif direction == "温" and nature["cold_ratio"] > NATURE_MISMATCH_THRESHOLD:
        warnings.append(
            _warn(
                "warn",
                "nature_mismatch",
                f"药证方向提示：本例治法属辛温（温），方中寒凉药占比 {nature['cold_ratio']:.0%}，请复核药证是否相符",
            )
        )

    return {
        "items": out_items,
        "checks": {
            "compatibility": compat,
            "pregnancy": [w for w in warnings if w["code"] == "pregnancy"],
            "dose": [w for w in warnings if w["code"].startswith("dose")],
            "nature": nature,
        },
        "warnings": warnings,
        "has_error": any(w["level"] == "error" for w in warnings),
    }


def _to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def list_herbs() -> list[dict]:
    """药材库清单（供医生站手工加药时选择，避免手输别名导致无法校验）。"""
    data = _data()
    out = []
    for name, h in data["herbs"].items():
        out.append(
            {
                "name": name,
                "pharm": h.get("pharm", name),
                "nature": h.get("nature", ""),
                "flavor": h.get("flavor", ""),
                "dose_min": h.get("dose_min"),
                "dose_max": h.get("dose_max"),
                "unit": h.get("unit", "g"),
                "effect": h.get("effect", ""),
                "category": h.get("category", ""),
                "decoction": h.get("decoction", ""),
                "pregnancy": h.get("pregnancy", ""),
            }
        )
    return out


def build_prescription(syndrome_id: str, matched: list[str] | set[str], flags: list[str] | None = None) -> dict:
    """证型 -> 治法方药建议：模板实例化 + 随证加减 + 安全校验。"""
    data = _data()
    f = data["formulas"][syndrome_id]
    matched_set = set(matched or [])
    herbs = data["herbs"]

    items = [
        {"herb": c["herb"], "dose": c["dose"], "role": c["role"], "origin": "模板"}
        for c in f["composition"]
    ]
    applied = []
    for mod in f.get("modifications", []):
        if not all(w in matched_set for w in mod["when"]):
            continue
        add = mod["add"]
        if any(i["herb"] == add["herb"] for i in items):
            continue
        unit = herbs[add["herb"]]["unit"]
        items.append({"herb": add["herb"], "dose": add["dose"], "role": "加减", "origin": "随证加减"})
        applied.append(
            {
                "when": mod["when"],
                "add": f"{add['herb']} {add['dose']}{unit}",
                "note": mod.get("note", ""),
            }
        )

    v = validate(items, direction=f.get("direction"), flags=flags)
    clean_items = [
        {
            "herb": i["herb"],
            "pharm": i.get("pharm", i["herb"]),
            "dose": i.get("dose"),
            "unit": i.get("unit", "g"),
            "role": i.get("role", "—"),
            "nature": i.get("nature", ""),
            "flavor": i.get("flavor", ""),
            "meridian": i.get("meridian", []),
            "dose_min": i.get("dose_min"),
            "dose_max": i.get("dose_max"),
            "decoction": i.get("decoction", ""),
            "effect": i.get("effect", ""),
            "origin": i.get("origin", "模板"),
            "alert": i.get("alert", ""),
        }
        for i in v["items"]
    ]
    return {
        "syndrome_id": syndrome_id,
        "formula": f["name"],
        "sources": f.get("sources", []),
        "direction": f.get("direction", ""),
        "cautions": f.get("cautions", []),
        "items": clean_items,
        "modifications_applied": applied,
        "checks": v["checks"],
        "warnings": v["warnings"],
        "has_error": v["has_error"],
        "summary": "、".join(f"{i['herb']}{i['dose']}{i['unit']}" for i in clean_items if i.get("dose") is not None),
        "disclaimer": PRESCRIPTION_DISCLAIMER,
    }
