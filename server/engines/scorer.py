from engines import prescription
from engines.kg import ROLE_LABELS, ROLE_WEIGHTS, get_kg


def score_syndrome(syndrome: dict, matched: set[str], conflict_pairs: list[tuple[str, str]], penalty: float,
                   flags: list[str] | None = None) -> dict:
    kg = get_kg()
    roles = kg.roles[syndrome["id"]]
    total = sum(ROLE_WEIGHTS[r] for r in roles.values())
    evidence = []
    hit_weight = 0.0
    for name, role in roles.items():
        if name in matched:
            w = ROLE_WEIGHTS[role]
            hit_weight += w
            evidence.append({"symptom": name, "type": ROLE_LABELS[role], "weight": w})
    raw = hit_weight / total if total else 0.0

    # 互斥约束：命中的冲突对每对扣分，并标记存在互斥证据
    triggered = [p for p in conflict_pairs if p[0] in matched and p[1] in matched]
    score = max(0.0, raw - penalty * len(triggered))
    return {
        "syndrome_id": syndrome["id"],
        "syndrome": syndrome["name"],
        "category": syndrome["category"],
        "score": round(score, 4),
        "raw_score": round(raw, 4),
        "evidence": evidence,
        "conflict": bool(triggered),
        "conflict_pairs": [list(p) for p in triggered],
        "treatment": syndrome["treatment"],
        "formula": syndrome["formula"],
        "herbs": syndrome["herbs"],
        "differentiate": syndrome.get("differentiate", ""),
        # 治法方药建议：模板组成 + 随证加减 + 安全校验（纯规则，不经 LLM）
        "prescription": prescription.build_prescription(syndrome["id"], matched, flags),
    }


def rank(matched_names: list[str], top_k: int = 3, flags: list[str] | None = None) -> list[dict]:
    kg = get_kg()
    matched = set(matched_names)
    conflict_pairs = [(a, b) for a, b in kg.conflicts]
    results = [
        score_syndrome(s, matched, conflict_pairs, kg.conflict_penalty, flags) for s in kg.syndromes
    ]
    results.sort(key=lambda r: (r["score"], r["raw_score"]), reverse=True)
    return results[:top_k]
