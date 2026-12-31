import json
from functools import lru_cache
from pathlib import Path

from core import config

ROLE_WEIGHTS = {"primary": 1.0, "secondary": 0.6, "tongue_pulse": 0.8}
ROLE_LABELS = {"primary": "主症", "secondary": "次症", "tongue_pulse": "舌脉"}


class KnowledgeGraph:
    def __init__(self, kg_path: Path, synonyms_path: Path):
        raw = json.loads(kg_path.read_text(encoding="utf-8"))
        self.syndromes = raw["syndromes"]
        self.symptoms = raw["symptoms"]
        self.conflicts = raw.get("conflicts", [])
        self.conflict_penalty = float(raw.get("conflict_penalty", 0.15))
        self.symptom_by_name = {s["name"]: s for s in self.symptoms}
        self.symptom_by_id = {s["id"]: s for s in self.symptoms}
        self.syndrome_by_name = {s["name"]: s for s in self.syndromes}
        self.syndrome_by_id = {s["id"]: s for s in self.syndromes}

        # 每个证型的症状角色表: {syndrome_id: {symptom_name: role}}
        self.roles = {}
        for syn in self.syndromes:
            role_map = {}
            for role in ("primary", "secondary", "tongue_pulse"):
                for name in syn.get(role, []):
                    if name not in self.symptom_by_name:
                        raise ValueError(f"证型 {syn['name']} 引用了未定义症状: {name}")
                    role_map[name] = role
            self.roles[syn["id"]] = role_map

        # 别名表: alias -> 标准症状名
        self.aliases = {}
        for s in self.symptoms:
            for alias in s.get("synonyms", []):
                self.aliases[alias] = s["name"]
        extra = json.loads(synonyms_path.read_text(encoding="utf-8")).get("aliases", {})
        for alias, standard in extra.items():
            if standard not in self.symptom_by_name:
                raise ValueError(f"synonyms.json 指向未定义症状: {alias} -> {standard}")
            self.aliases[alias] = standard
        for s in self.symptoms:  # 标准名自身也可匹配
            self.aliases.setdefault(s["name"], s["name"])
        # 长词优先
        self.terms = sorted(self.aliases.keys(), key=len, reverse=True)

    def role_of(self, syndrome_id: str, symptom_name: str):
        return self.roles[syndrome_id].get(symptom_name)

    def weight_of(self, role: str) -> float:
        return ROLE_WEIGHTS[role]

    def all_symptom_names(self) -> list[str]:
        return [s["name"] for s in self.symptoms]


@lru_cache(maxsize=1)
def get_kg() -> KnowledgeGraph:
    return KnowledgeGraph(config.DATA_DIR / "kg.json", config.DATA_DIR / "synonyms.json")
