"""舌象推理（阶段 2，选做）：舌质 / 舌苔多标签分类 -> 证候要素。

预留统一入口 infer(image_path) -> {"tongue_body": [...], "tongue_coating": [...]}。
模型未就绪时抛出明确错误，接口层据此返回可控提示。
"""
from pathlib import Path

from core.response import ApiError

# 舌质 / 舌苔候选标签（与 kg.json 舌脉症状名对齐）
BODY_LABELS = ["舌质红", "舌红", "舌边红"]
COATING_LABELS = ["舌苔薄白", "舌苔薄黄", "舌苔白腻", "舌苔薄黄腻", "少苔", "少津"]


def infer(image_path: Path) -> dict:
    model_path = image_path.parent.parent / "models" / "tongue_classifier.pt"
    if not model_path.exists():
        raise ApiError("舌象识别模型未部署（阶段 2 选做功能）", code=2002, status_code=503)
    # 阶段 2 在此加载微调后的多标签分类模型并推理
    raise ApiError("舌象识别模型尚未接入", code=2002, status_code=503)
