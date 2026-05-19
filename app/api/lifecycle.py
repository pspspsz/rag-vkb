"""生命周期 API"""
from fastapi import APIRouter, Query, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime

from app.services.lifecycle_mgr import LifecycleManager
from app.core.config_loader import ConfigLoader

router = APIRouter(tags=["lifecycle"])
cfg_lifecycle = ConfigLoader()
mgr = LifecycleManager()
mgr = LifecycleManager()


# ---- ERP Webhook ----

class ERPWebhookPayload(BaseModel):
    product_id: str
    collection: str = "product_knowledge"
    content: str = ""
    event: str  # product_created / product_updated / product_deleted / product_offline
    metadata: Dict[str, Any] = {}


@router.post("/lifecycle/webhook/erp")
def erp_webhook(payload: ERPWebhookPayload):
    """ERP 商品状态变更 webhook"""
    return mgr.handle_erp_webhook(
        product_id=payload.product_id,
        collection=payload.collection,
        content=payload.content,
        event=payload.event,
        metadata=payload.metadata
    )


# ---- 平台爬取 ----

class CrawlResultPayload(BaseModel):
    platform: str
    rule_id: str
    content: str
    source_url: str
    effective_date: Optional[str] = None


@router.post("/lifecycle/crawl-result")
def crawl_result(payload: CrawlResultPayload):
    """平台规则爬取结果入库"""
    return mgr.handle_crawl_result(
        platform=payload.platform,
        rule_id=payload.rule_id,
        content=payload.content,
        source_url=payload.source_url,
        effective_date=payload.effective_date or datetime.now().isoformat()
    )


# ---- 老板决策 ----

class BossDecisionPayload(BaseModel):
    content: str
    collection: str = "decision_review"
    owner: str
    metadata: Dict[str, Any] = {}


@router.post("/lifecycle/boss-decision")
def boss_decision(payload: BossDecisionPayload):
    """老板决策入库 (unverified)"""
    return mgr.handle_boss_decision(
        content=payload.content,
        collection=payload.collection,
        owner=payload.owner,
        metadata=payload.metadata
    )


# ---- 续期 ----

class RenewRequest(BaseModel):
    collection: str
    knowledge_id: str


@router.post("/lifecycle/renew")
def renew_entry(req: RenewRequest):
    """续期知识条目"""
    return mgr.renew(req.collection, req.knowledge_id)


# ---- 过期查询 ----

@router.get("/lifecycle/expiring")
def get_expiring(days: int = Query(7, description="提前多少天查询即将过期的条目")):
    """获取即将过期的知识条目"""
    items = mgr.get_expiring(days=days)
    return {"count": len(items), "days": days, "items": items}


# ---- 触发清理 ----

@router.post("/lifecycle/trigger-cleanup")
def trigger_cleanup(background_tasks: BackgroundTasks):
    """手动触发清理任务"""
    # 同步执行，简单直接
    report = mgr.cleanup_expired()
    return {"message": "清理完成", "report": report}


# ---- 生命周期规则查询 ----

@router.get("/lifecycle/rules")
def get_lifecycle_rules():
    """获取所有生命周期规则"""
    return cfg_lifecycle.lifecycle
