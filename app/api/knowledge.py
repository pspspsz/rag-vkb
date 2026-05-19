"""知识条目 CRUD API"""
import uuid
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, HTTPException, Query
from app.models.knowledge import (
    KnowledgeEntry, KnowledgeCreate, KnowledgeUpdate, KnowledgeFilter,
    KnowledgeStatus
)
from app.core.chroma_store import ChromaStore
from app.core.embedding import EmbeddingService
from app.core.config_loader import ConfigLoader

router = APIRouter(tags=["knowledge"])
store = ChromaStore()
embedder = EmbeddingService()
cfg = ConfigLoader()


@router.post("/knowledge", status_code=201)
def create_knowledge(entry: KnowledgeCreate):
    """创建知识条目并向量化入库"""
    kid = entry.knowledge_id or str(uuid.uuid4())
    now = datetime.now().isoformat()

    source_rule = cfg.get_source_rule(entry.source_type)
    default_status = source_rule.get("default_status", "active")
    valid_until = entry.valid_until or source_rule.get("valid_until_required", False)

    emb = embedder.embed(entry.content)

    metadata = {
        "knowledge_id": kid,
        "collection": entry.collection,
        "knowledge_type": entry.knowledge_type,
        "shop_id": entry.shop_id or "",
        "brand": entry.brand or "",
        "platform": entry.platform or "",
        "department": entry.department or "",
        "permission_level": entry.permission_level.value,
        "owner_department": entry.owner_department or "",
        "source_type": entry.source_type,
        "source_id": entry.source_id or "",
        "risk_level": entry.risk_level.value,
        "status": default_status,
        "valid_until": valid_until if isinstance(valid_until, str) else "",
        "created_at": now,
        "updated_at": now
    }

    store.upsert(entry.collection, ids=[kid], embeddings=[emb], documents=[entry.content], metadatas=[metadata])
    return {"knowledge_id": kid, "status": default_status, "message": "知识条目已创建"}


@router.get("/knowledge/{knowledge_id}")
def get_knowledge(knowledge_id: str, collection: str = Query(...)):
    """获取单个知识条目 (需要指定collection)"""
    res = store.query(collection, embedder.embed(""), n_results=100, where={"knowledge_id": knowledge_id})
    ids = res.get("ids", [[]])[0]
    if knowledge_id not in ids:
        raise HTTPException(404, "知识条目不存在")
    idx = ids.index(knowledge_id)
    return {
        "knowledge_id": knowledge_id,
        "collection": collection,
        "content": res.get("documents", [[]])[0][idx],
        "metadata": res.get("metadatas", [[]])[0][idx]
    }


@router.put("/knowledge/{knowledge_id}")
def update_knowledge(knowledge_id: str, collection: str, update: KnowledgeUpdate):
    """更新知识条目 — 需要重新embedding并upsert"""
    # 先获取现有条目
    res = store.query(collection, embedder.embed(""), n_results=100, where={"knowledge_id": knowledge_id})
    ids = res.get("ids", [[]])[0]
    if knowledge_id not in ids:
        raise HTTPException(404, "知识条目不存在")

    idx = ids.index(knowledge_id)
    doc = res.get("documents", [[]])[0][idx]
    meta = res.get("metadatas", [[]])[0][idx]

    if update.content:
        doc = update.content
    if update.status:
        meta["status"] = update.status.value
    if update.permission_level:
        meta["permission_level"] = update.permission_level.value
    if update.risk_level:
        meta["risk_level"] = update.risk_level.value
    if update.valid_until is not None:
        meta["valid_until"] = update.valid_until
    if update.version:
        meta["version"] = update.version
    meta["updated_at"] = datetime.now().isoformat()

    emb = embedder.embed(doc)
    store.upsert(collection, ids=[knowledge_id], embeddings=[emb], documents=[doc], metadatas=[meta])
    return {"knowledge_id": knowledge_id, "message": "知识条目已更新"}


@router.delete("/knowledge/{knowledge_id}")
def delete_knowledge(knowledge_id: str, collection: str):
    """软删除 — 将状态设为 inactive"""
    return update_knowledge(knowledge_id, collection,
                            KnowledgeUpdate(status=KnowledgeStatus.inactive))
