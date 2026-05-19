"""机制1：跨库加权合并检索

final_score = library_weight × normalized_internal_score
硬下限：关键库在指定场景下权重不可低于配置值
"""
import math
from typing import List, Dict, Any, Optional
from app.core.config_loader import ConfigLoader
from app.core.embedding import EmbeddingService
from app.core.chroma_store import ChromaStore


class MergeRanker:

    def __init__(self):
        self.cfg = ConfigLoader()
        self.store = ChromaStore()
        self.embedder = EmbeddingService()

    def rank(self, query: str, scenario: str = "general",
             filters: Optional[Dict[str, Any]] = None,
             top_k: int = 20) -> dict:
        """执行跨库加权检索，返回合并排序结果"""
        sc = self.cfg.get_scenario(scenario)
        if not sc:
            sc = self.cfg.get_scenario("general")

        weights = sc.get("weights", {})
        hard_limits = sc.get("hard_lower_limits", {})
        settings = self.cfg.settings["retrieval"]
        per_lib_k = settings.get("default_top_k", 10)
        min_sim = settings.get("min_similarity", 0.3)

        # 检查硬下限
        self._enforce_hard_limits(weights, hard_limits)

        # 嵌入查询
        q_emb = self.embedder.embed(query)

        # 并行查询各库 (ChromaDB当前串行，生产可用asyncio)
        raw_results: Dict[str, list] = {}
        for col_name, weight in weights.items():
            if weight <= 0:
                continue
            try:
                where = self._build_where(filters, col_name)
                res = self.store.query(col_name, q_emb, n_results=per_lib_k, where=where)
                raw_results[col_name] = self._parse_chroma_response(res)
            except Exception as e:
                raw_results[col_name] = []

        # 归一化 + 加权
        all_scored = []
        for col_name, entries in raw_results.items():
            if not entries:
                continue
            weight = weights[col_name]
            normalized = self._normalize_scores(entries)
            for entry, norm_score in zip(entries, normalized):
                if norm_score < min_sim:
                    continue
                all_scored.append({
                    "knowledge_id": entry["id"],
                    "collection": col_name,
                    "content": entry["document"],
                    "raw_score": round(entry["distance"], 4),
                    "norm_score": round(norm_score, 4),
                    "weight": weight,
                    "score": round(weight * norm_score, 4),
                    "metadata": entry.get("metadata", {})
                })

        # 合并排序
        all_scored.sort(key=lambda x: x["score"], reverse=True)
        final = all_scored[:top_k]

        # 统计
        breakdown = {}
        for r in final:
            breakdown[r["collection"]] = breakdown.get(r["collection"], 0) + 1

        return {
            "total_hits": len(final),
            "results": final,
            "collection_breakdown": breakdown,
            "scenario": scenario
        }

    def _enforce_hard_limits(self, weights: dict, limits: dict):
        for lib, min_w in limits.items():
            current = weights.get(lib, 0)
            if current < min_w:
                weights[lib] = min_w

    def _normalize_scores(self, entries: list) -> List[float]:
        """将 ChromaDB 的 distance 分数归一化到 [0, 1]"""
        scores = [e.get("distance", 0) for e in entries]
        if not scores:
            return []
        min_s, max_s = min(scores), max(scores)
        if max_s == min_s:
            return [1.0] * len(scores)
        return [(s - min_s) / (max_s - min_s) for s in scores]

    def _parse_chroma_response(self, res: dict) -> list:
        entries = []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        distances = res.get("distances", [[]])[0]
        for i in range(len(ids)):
            entries.append({
                "id": ids[i],
                "document": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) else {},
                "distance": distances[i] if i < len(distances) else 0.0
            })
        return entries

    def _build_where(self, filters: dict, col_name: str) -> Optional[dict]:
        """根据用户 filter + collection 特性构建 ChromaDB where 条件"""
        if not filters:
            # 默认只检索 status=active 的知识
            return {"status": "active"}
        where = dict(filters)
        if "status" not in where:
            where["status"] = "active"
        return where
