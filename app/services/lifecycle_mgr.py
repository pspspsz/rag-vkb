"""机制2：知识生命周期管理

4 种知识来源对应的生命周期触发:
  - erp: webhook 驱动的自动更新
  - platform: 爬取 - 新版本 → 旧版自动 superseded
  - meeting: 入库必须填写 valid_until, 到期通知 + 续期
  - boss_decision: 入库为 unverified, 24h 不确认则归档
"""
import uuid
from datetime import datetime, timedelta
from typing import Optional, List, Dict
from app.core.config_loader import ConfigLoader
from app.core.chroma_store import ChromaStore
from app.core.embedding import EmbeddingService


class LifecycleManager:

    def __init__(self):
        self.cfg = ConfigLoader()
        self.store = ChromaStore()
        self.embedder = EmbeddingService()

    # ---- 1. ERP Webhook 处理 ----

    def handle_erp_webhook(self, product_id: str, collection: str,
                           content: str, event: str, metadata: dict) -> dict:
        """ERP 商品状态变更 → 自动更新知识库"""
        rule = self.cfg.get_source_rule("erp")
        now = datetime.now().isoformat()

        if event in ("product_deleted", "product_offline"):
            # 标记所有含该 product_id 的知识为 inactive
            self._mark_inactive_by_filter(collection, {"product_id": product_id})
            return {"action": "deactivated", "product_id": product_id, "event": event}

        if event in ("product_created", "product_updated"):
            kid = f"erp_{product_id}_{int(datetime.now().timestamp())}"
            emb = self.embedder.embed(content)
            meta = {
                **metadata,
                "knowledge_id": kid,
                "source_type": "erp",
                "product_id": product_id,
                "status": rule.get("default_status", "active"),
                "created_at": now,
                "updated_at": now
            }
            self.store.upsert(collection, ids=[kid], embeddings=[emb],
                              documents=[content], metadatas=[meta])
            return {"action": "upserted", "knowledge_id": kid, "event": event}

        return {"action": "ignored", "event": event}

    # ---- 2. 平台规则爬取处理 ----

    def handle_crawl_result(self, platform: str, rule_id: str,
                            content: str, source_url: str,
                            effective_date: str) -> dict:
        """平台新规则入库 → 旧版本自动 superseded"""
        rule = self.cfg.get_source_rule("platform")
        now = datetime.now().isoformat()

        # 查找旧版本
        old = self._find_by_filter("platform_rules", {"platform": platform, "rule_id": rule_id})
        for item in old:
            meta = item.get("metadata", {})
            meta["status"] = "superseded"
            meta["updated_at"] = now
            # 更新旧条目的 metadata
            self._update_metadata("platform_rules", item["id"], item["document"], meta)

        # 插入新版本
        kid = f"crawl_{platform}_{rule_id}_{int(datetime.now().timestamp())}"
        emb = self.embedder.embed(content)
        meta = {
            "knowledge_id": kid,
            "collection": "platform_rules",
            "platform": platform,
            "rule_id": rule_id,
            "source_type": "platform",
            "source_url": source_url,
            "status": rule.get("default_status", "active"),
            "valid_from": effective_date,
            "created_at": now,
            "updated_at": now
        }
        self.store.upsert("platform_rules", ids=[kid], embeddings=[emb],
                          documents=[content], metadatas=[meta])
        return {"action": "created_new_version", "knowledge_id": kid,
                "superseded_count": len(old)}

    # ---- 3. 会议决策 / 钉钉群提炼 ----

    def validate_meeting_entry(self, entry: dict) -> dict:
        """验证会议决策条目必须有 valid_until"""
        rule = self.cfg.get_source_rule("meeting")
        errors = []

        if not entry.get("valid_until"):
            errors.append("meeting 来源必须填写 valid_until")

        if errors:
            return {"valid": False, "errors": errors}
        return {"valid": True}

    # ---- 4. 老板口头决策 ----

    def handle_boss_decision(self, content: str, collection: str,
                             owner: str, metadata: dict) -> dict:
        """老板决策入库为 unverified, 24h 需确认"""
        rule = self.cfg.get_source_rule("boss_decision")
        now = datetime.now()
        timeout_hours = rule.get("verification_timeout_hours", 24)

        kid = f"boss_{uuid.uuid4().hex[:12]}"
        emb = self.embedder.embed(content)
        meta = {
            **metadata,
            "knowledge_id": kid,
            "source_type": "boss_decision",
            "status": "unverified",
            "owner": owner,
            "confirmed_at": "",
            "verification_deadline": (now + timedelta(hours=timeout_hours)).isoformat(),
            "created_at": now.isoformat(),
            "updated_at": now.isoformat()
        }
        self.store.upsert(collection, ids=[kid], embeddings=[emb],
                          documents=[content], metadatas=[meta])
        return {"knowledge_id": kid, "status": "unverified",
                "deadline": meta["verification_deadline"],
                "message": f"需在 {timeout_hours}h 内由 {owner} 确认"}

    # ---- 续期 ----

    def renew(self, collection: str, knowledge_id: str) -> dict:
        """续期知识条目 (最多3次)"""
        entry = self._get_entry(collection, knowledge_id)
        if not entry:
            return {"success": False, "message": "知识条目不存在"}

        meta = entry.get("metadata", {})
        source_type = meta.get("source_type", "manual")
        rule = self.cfg.get_source_rule(source_type)

        if not rule.get("renewal_allowed", False):
            return {"success": False, "message": f"{source_type} 来源不支持续期"}

        max_renewals = rule.get("max_renewals", 3)
        renew_count = meta.get("renew_count", 0)
        if renew_count >= max_renewals:
            # 强制标记 expired，要求人工审核
            self._update_status(collection, knowledge_id, entry.get("document", ""),
                                meta, "expired")
            return {"success": False,
                    "message": f"已达最大续期次数 ({max_renewals}/{max_renewals})，已标记为 expired，需人工审核"}

        extension_days = rule.get("renewal_extension_days", 30)
        new_until = (datetime.now() + timedelta(days=extension_days)).isoformat()
        meta["valid_until"] = new_until
        meta["renew_count"] = renew_count + 1
        meta["updated_at"] = datetime.now().isoformat()

        self._update_metadata(collection, knowledge_id, entry.get("document", ""), meta)
        return {"success": True, "knowledge_id": knowledge_id,
                "new_valid_until": new_until,
                "renew_count": meta["renew_count"],
                "remaining": max_renewals - meta["renew_count"]}

    # ---- 清理任务 ----

    def cleanup_expired(self) -> dict:
        """清理过期条目 → 到期超过archive_after_expiry_days的标记为 archived"""
        rule = self.cfg.lifecycle.get("cleanup", {})
        archive_days = rule.get("archive_after_expiry_days", 90)
        cutoff = (datetime.now() - timedelta(days=archive_days)).isoformat()
        report = {"archived": 0, "expired": 0, "checked_collections": []}

        for col_name in self.store.list_collections():
            try:
                report["checked_collections"].append(col_name)
                # 查找 expired 超过 cutoff 的条目
                expired_entries = self._find_by_filter(col_name, {"status": "expired"})
                for entry in expired_entries:
                    meta = entry.get("metadata", {})
                    if meta.get("updated_at", "") < cutoff:
                        meta["status"] = "archived"
                        self._update_metadata(col_name, entry["id"],
                                              entry.get("document", ""), meta)
                        report["archived"] += 1

                # 查找 valid_until < now 的 active 条目
                active_entries = self._find_by_filter(col_name, {"status": "active"})
                now = datetime.now().isoformat()
                for entry in active_entries:
                    meta = entry.get("metadata", {})
                    valid_until = meta.get("valid_until", "")
                    if valid_until and valid_until < now:
                        meta["status"] = "expired"
                        self._update_metadata(col_name, entry["id"],
                                              entry.get("document", ""), meta)
                        report["expired"] += 1

                # 查找 unverified 超过 24h 的条目
                unverified_entries = self._find_by_filter(col_name, {"status": "unverified"})
                for entry in unverified_entries:
                    meta = entry.get("metadata", {})
                    deadline = meta.get("verification_deadline", "")
                    if deadline and deadline < now:
                        meta["status"] = "archived"
                        self._update_metadata(col_name, entry["id"],
                                              entry.get("document", ""), meta)
                        report["archived"] += 1
            except Exception as e:
                report[f"error_{col_name}"] = str(e)

        return report

    def get_expiring(self, days: int = 7) -> list:
        """获取将在 N 天内过期的条目"""
        cutoff = (datetime.now() + timedelta(days=days)).isoformat()
        now = datetime.now().isoformat()
        expiring = []

        for col_name in self.store.list_collections():
            try:
                entries = self._find_by_filter(col_name, {"status": "active"})
                for entry in entries:
                    meta = entry.get("metadata", {})
                    valid_until = meta.get("valid_until", "")
                    if valid_until and now < valid_until < cutoff:
                        expiring.append({
                            "knowledge_id": entry["id"],
                            "collection": col_name,
                            "content_preview": entry.get("document", "")[:200],
                            "valid_until": valid_until,
                            "renew_count": meta.get("renew_count", 0)
                        })
            except Exception:
                pass
        return expiring

    # ---- 内部辅助 ----

    def _mark_inactive_by_filter(self, collection: str, where: dict):
        entries = self._find_by_filter(collection, where)
        for entry in entries:
            meta = entry.get("metadata", {})
            meta["status"] = "inactive"
            self._update_metadata(collection, entry["id"], entry.get("document", ""), meta)

    def _find_by_filter(self, collection: str, where: dict) -> list:
        """根据 metadata 条件查找条目 (遍历方式, 小规模适用)"""
        results = []
        try:
            # 用空 embedding + 大 n_results 拉取全部
            dummy = self.embedder.embed("dummy query")
            res = self.store.query(collection, dummy, n_results=500)
            ids = res.get("ids", [[]])[0]
            docs = res.get("documents", [[]])[0]
            metas = res.get("metadatas", [[]])[0]
            for i in range(len(ids)):
                meta = metas[i] if i < len(metas) else {}
                if self._match_filter(meta, where):
                    results.append({"id": ids[i], "document": docs[i] if i < len(docs) else "", "metadata": meta})
        except Exception:
            pass
        return results

    def _get_entry(self, collection: str, knowledge_id: str) -> Optional[dict]:
        entries = self._find_by_filter(collection, {"knowledge_id": knowledge_id})
        return entries[0] if entries else None

    def _update_metadata(self, collection: str, kid: str, doc: str, meta: dict):
        emb = self.embedder.embed(doc)
        self.store.upsert(collection, ids=[kid], embeddings=[emb],
                          documents=[doc], metadatas=[meta])

    def _update_status(self, collection: str, kid: str, doc: str, meta: dict, status: str):
        meta["status"] = status
        meta["updated_at"] = datetime.now().isoformat()
        self._update_metadata(collection, kid, doc, meta)

    @staticmethod
    def _match_filter(meta: dict, where: dict) -> bool:
        for k, v in where.items():
            if meta.get(k) != v:
                return False
        return True
