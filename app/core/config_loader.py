"""YAML 配置加载器 — 单例，启动时加载全部配置"""
import os
import yaml
from typing import List, Optional

_CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "config")


class ConfigLoader:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self):
        self.settings = self._read("settings.yaml")
        self.weights = self._read("collection_weights.yaml")
        self.lifecycle = self._read("lifecycle_rules.yaml")
        self.permissions = self._read("role_permissions.yaml")

    def _read(self, filename: str) -> dict:
        path = os.path.join(_CONFIG_DIR, filename)
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def reload(self):
        self._load()

    # ---- 便捷方法 ----

    def get_collections(self) -> List[str]:
        return self.settings["chromadb"]["collection_names"]

    def is_demo_mode(self) -> bool:
        return self.settings["app"]["demo_mode"]

    def get_embedding_config(self) -> dict:
        return self.settings["embedding"]

    def get_scenario(self, name: str) -> Optional[dict]:
        return self.weights.get("scenarios", {}).get(name)

    def list_scenarios(self) -> List[dict]:
        return [{"name": k, "description": v.get("description", "")}
                for k, v in self.weights.get("scenarios", {}).items()]

    def get_source_rule(self, source_type: str) -> dict:
        return self.lifecycle.get("source_types", {}).get(source_type, {})

    def get_role_permission(self, role: str) -> dict:
        return self.permissions.get("roles", {}).get(role, {})

    def get_role_max_level(self, role: str, knowledge_type: str) -> int:
        perm = self.get_role_permission(role)
        if not perm:
            return 0
        overrides = perm.get("overrides", {})
        if knowledge_type in overrides:
            return self._level_to_int(overrides[knowledge_type])
        default = perm.get("defaults", {}).get("*", "L0")
        return self._level_to_int(default)

    def get_forbidden_words(self) -> List[str]:
        words = []
        for group in self.permissions.get("forbidden_words", []):
            words.extend(group.get("words", []))
        return words

    @staticmethod
    def _level_to_int(level: str) -> int:
        return int(level.lstrip("L"))
