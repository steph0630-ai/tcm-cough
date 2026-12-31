import os
import uuid
from pathlib import Path

from core import config
from core.response import ApiError

# 全局懒加载 faster-whisper 模型
_model = None
MODEL_SIZE = os.environ.get("TCM_WHISPER_MODEL", "small")


def _get_model():
    global _model
    if _model is None:
        try:
            from faster_whisper import WhisperModel  # 阶段 2 可选依赖
        except ImportError:
            raise ApiError("语音识别未启用：服务端未安装 faster-whisper", code=2001, status_code=503)
        _model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    return _model


def save_upload(filename: str, data: bytes, subdir: str) -> tuple[str, Path]:
    ext = Path(filename or "file.bin").suffix.lower() or ".bin"
    uid = uuid.uuid4().hex
    folder = config.STORAGE_DIR / subdir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uid}{ext}"
    path.write_bytes(data)
    return uid, path


def transcribe(audio_path: Path) -> dict:
    """音频 -> 文本 -> 中医术语纠错。未安装 faster-whisper 时返回明确错误。"""
    model = _get_model()
    segments, info = model.transcribe(str(audio_path), language="zh", vad_filter=True)
    text = "".join(seg.text for seg in segments).strip()
    from engines.normalizer import correct_terms

    corrected, corrections = correct_terms(text)
    return {
        "raw_text": text,
        "text": corrected,
        "corrections": corrections,
        "language": getattr(info, "language", "zh"),
        "duration": round(getattr(info, "duration", 0.0), 2),
    }
