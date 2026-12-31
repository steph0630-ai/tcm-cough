import json
import re

from engines.kg import get_kg
from llm import client as llm_client

_SEP = re.compile(r"[，,。.；;、！!？?\s\n\r\t]+")


def _dictionary_match(text: str):
    """最长匹配扫描。返回 (命中列表[(原词, 标准名)], 未覆盖片段列表)。"""
    kg = get_kg()
    covered = [False] * len(text)
    hits = []  # (start, raw, standard)
    i = 0
    n = len(text)
    while i < n:
        if covered[i]:
            i += 1
            continue
        matched_term = None
        for term in kg.terms:
            if text.startswith(term, i):
                matched_term = term
                break
        if matched_term:
            standard = kg.aliases[matched_term]
            hits.append((i, matched_term, standard))
            for j in range(i, i + len(matched_term)):
                covered[j] = True
            i += len(matched_term)
        else:
            i += 1
    unmatched_raw = "".join(ch if not c else "" for ch, c in zip(text, covered))
    segments = [s for s in _SEP.split(unmatched_raw) if s.strip()]
    hits.sort(key=lambda x: x[0])
    return hits, segments


def _dedupe(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _llm_extract(text: str, candidates: list[str]) -> list[str]:
    """LLM 只做抽取：给定标准症状名全集，只允许从中选。未配置 Key 时返回空。"""
    kg = get_kg()
    all_names = kg.all_symptom_names()
    prompt = (
        "你是中医症状术语归一化助手。请从患者的症状描述中抽取症状，"
        "并且只能从以下标准症状名列表中选取，禁止创造新词或改写：\n"
        + "、".join(all_names)
        + "\n只返回 JSON 字符串数组，例如 [\"干咳\",\"口干\"]；没有可抽取的返回 []。"
    )
    content = llm_client.chat(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"患者描述：{text}"},
        ],
        temperature=0.0,
        max_tokens=256,
    )
    if not content:
        return []
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", content)
    try:
        arr = json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", content, re.S)
        if not m:
            return []
        try:
            arr = json.loads(m.group(0))
        except json.JSONDecodeError:
            return []
    if not isinstance(arr, list):
        return []
    valid = []
    for item in arr:
        if isinstance(item, str) and item in kg.symptom_by_name:
            valid.append(item)
    return _dedupe(valid)


def _edit_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _pinyin(s: str):
    try:
        from pypinyin import lazy_pinyin

        return "".join(lazy_pinyin(s))
    except ImportError:
        return None


def correct_terms(text: str) -> tuple[str, list[dict]]:
    """ASR 中医术语纠错：在主诉文本中查找与标准症状名/别名拼音相同或编辑距离=1 的片段并替换。
    返回 (纠错后文本, 纠错记录)。未安装 pypinyin 时退化为仅编辑距离纠错。"""
    kg = get_kg()
    vocab = {**kg.aliases, **{n: n for n in kg.symptom_by_name}}
    targets = sorted(vocab.keys(), key=len, reverse=True)
    corrections: list[dict] = []
    out = text
    i = 0
    while i < len(out):
        replaced = False
        for name in targets:
            L = len(name)
            if L < 3 or i + L > len(out):
                continue
            window = out[i:i + L]
            if window == name:
                replaced = True
                i += L
                break
            same_len = len(window) == L
            dist = _edit_distance(window, name)
            py_same = same_len and _pinyin(window) == _pinyin(name)
            if (dist == 1 and (same_len or L >= 4)) or (py_same and window != name):
                corrections.append({"raw": window, "corrected": name, "reason": "pinyin" if py_same else "edit"})
                out = out[:i] + name + out[i + L:]
                i += L
                replaced = True
                break
        if not replaced:
            i += 1
    return out, corrections


def normalize(text: str, use_llm: bool = True) -> dict:
    """文本 -> 标准症状。词典最长匹配为主，未覆盖片段交 LLM 兜底再回词典校验。"""
    text = (text or "").strip()
    if not text:
        return {"matched": [], "unmatched": [], "hits": [], "llm_used": False, "llm_candidates": []}

    hits, segments = _dictionary_match(text)
    matched = _dedupe([h[2] for h in hits])
    llm_used = False
    llm_candidates = []

    if segments and use_llm and llm_client and llm_client.config.LLM_API_KEY:
        leftover = "，".join(segments)
        candidates = _llm_extract(leftover, matched)
        if candidates:
            llm_used = True
            llm_candidates = candidates
            matched = _dedupe(matched + candidates)

    return {
        "matched": matched,
        "unmatched": segments,
        "hits": [{"raw": raw, "symptom": std} for _, raw, std in hits],
        "llm_used": llm_used,
        "llm_candidates": llm_candidates,
    }
