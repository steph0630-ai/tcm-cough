from core import config
from engines import normalizer, risk, scorer


def diagnose(text: str, use_llm: bool = True, flags: list[str] | None = None) -> dict:
    """主链路：风险闸门 -> 归一化 -> 加权打分(含互斥约束) -> Top-3 组装（含治法方药建议）。"""
    text = (text or "").strip()
    flags = list(flags or [])
    gate = risk.check_risk(text)
    base = {
        "blocked": gate["blocked"],
        "risk_reason": gate["reason"],
        "advice": gate["advice"],
        "disclaimer": config.DISCLAIMER,
        "raw_text": text,
        # 患者特征标记（如 pregnant）：用于方药安全校验的妊娠用药分支
        "flags": flags,
    }
    if gate["blocked"]:
        # 命中红旗：直接转诊提示，跳过辨证，不生成预问诊单
        base.update({"matched": [], "unmatched": [], "top": [], "conflicts": [], "llm_used": False})
        return base

    norm = normalizer.normalize(text, use_llm=use_llm)
    top = scorer.rank(norm["matched"], top_k=3, flags=flags)
    conflicts = sorted({tuple(p) for r in top for p in r["conflict_pairs"]})
    base.update(
        {
            "matched": norm["matched"],
            "unmatched": norm["unmatched"],
            "top": top,
            "conflicts": [list(c) for c in conflicts],
            "llm_used": norm["llm_used"],
        }
    )
    return base
