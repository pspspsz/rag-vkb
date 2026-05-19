"""检索 API"""
from fastapi import APIRouter, HTTPException
from app.models.search import SearchRequest, SearchResult, ScoredEntry
from app.services.merge_ranker import MergeRanker
from app.core.config_loader import ConfigLoader

router = APIRouter(tags=["search"])
cfg = ConfigLoader()


@router.post("/search", response_model=SearchResult)
def search(req: SearchRequest):
    """跨库加权检索"""
    ranker = MergeRanker()
    raw = ranker.rank(
        query=req.query,
        scenario=req.scenario,
        filters=req.filters,
        top_k=req.top_k
    )

    results = []
    for r in raw["results"]:
        results.append(ScoredEntry(
            knowledge_id=r["knowledge_id"],
            collection=r["collection"],
            content=r["content"][:500],
            score=r["score"],
            raw_score=r["raw_score"],
            weight=r["weight"],
            metadata=r.get("metadata")
        ))

    output_level = cfg.get_role_max_level(req.user_role, "general")

    return SearchResult(
        query=req.query,
        scenario=req.scenario,
        user_role=req.user_role,
        output_level=output_level,
        total_hits=raw["total_hits"],
        results=results,
        collection_breakdown=raw["collection_breakdown"]
    )


@router.get("/scenarios")
def list_scenarios():
    """列出所有可用检索场景"""
    return {"scenarios": cfg.list_scenarios()}
