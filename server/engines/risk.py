from core import config

# 急症红旗（硬规则，不经过模型）。命中即拦截，直接返回转诊提示
RED_FLAGS = ["咯血", "痰中带血", "呼吸困难", "气促", "高热", "体重骤降", "胸痛"]

# 口语表达 -> 标准红旗
FLAG_ALIASES = {
    "咳血": "咯血",
    "咳出血": "咯血",
    "痰里有血": "痰中带血",
    "痰中带血": "痰中带血",
    "喘不过气": "呼吸困难",
    "呼吸不上来": "呼吸困难",
    "气短喘促": "气促",
    "高烧": "高热",
    "高烧不退": "高热",
    "持续高烧": "高热",
    "体重明显下降": "体重骤降",
    "体重突然下降": "体重骤降",
    "胸口痛": "胸痛",
}

# 这些短语不应被较短红旗误伤，匹配前先遮蔽
PROTECTED_PHRASES = [
    "痰中带血丝",  # 风燥伤肺、肺阴亏耗的次症，少量血丝不按大咯血拦截
]

ADVICE = "症状提示存在急症风险，请立即前往医院呼吸科或急诊就诊，本系统不提供辨证建议。"


def _mask(text: str) -> str:
    for p in PROTECTED_PHRASES:
        text = text.replace(p, " " * len(p))
    return text


def check_risk(text: str) -> dict:
    """返回 {blocked, reason, advice}；blocked=True 时调用方必须跳过辨证与预问诊单生成。"""
    masked = _mask(text or "")
    for flag in RED_FLAGS:
        if flag in masked:
            return {"blocked": True, "reason": flag, "advice": ADVICE, "disclaimer": config.DISCLAIMER}
    for alias, flag in FLAG_ALIASES.items():
        if alias in masked:
            return {"blocked": True, "reason": flag, "advice": ADVICE, "disclaimer": config.DISCLAIMER}
    return {"blocked": False, "reason": None, "advice": None, "disclaimer": config.DISCLAIMER}
