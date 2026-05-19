"""FastAPI 应用入口"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.core.config_loader import ConfigLoader
from app.core.embedding import EmbeddingService
from app.core.chroma_store import ChromaStore

_DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "dashboard")


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = ConfigLoader()
    emb_cfg = cfg.get_embedding_config()

    print(f"[init] Loading embedding model: {emb_cfg['model_name']}...")
    EmbeddingService().load(model_name=emb_cfg["model_name"], device=emb_cfg.get("device", "cpu"))
    print("[init] Embedding model loaded.")

    print(f"[init] Initializing ChromaDB (demo_mode={cfg.is_demo_mode()})...")
    ChromaStore().init(
        demo_mode=cfg.is_demo_mode(),
        persist_path=cfg.settings["chromadb"]["persist_path"],
        collection_names=cfg.get_collections()
    )
    print(f"[init] ChromaDB ready. Collections: {ChromaStore().list_collections()}")

    yield
    print("[shutdown] Server stopped.")


app = FastAPI(
    title="RAG-VKB 向量知识库",
    description="共用向量知识库体系 — 跨库检索、生命周期管理、脱敏控制",
    version="0.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# API 路由 (延迟导入以避免循环依赖)
from app.api.search import router as search_router
from app.api.knowledge import router as knowledge_router
from app.api.lifecycle import router as lifecycle_router
from app.api.desensitize import router as desensitize_router

app.include_router(search_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(lifecycle_router, prefix="/api")
app.include_router(desensitize_router, prefix="/api")


@app.get("/api/health")
def health():
    cfg = ConfigLoader()
    return {
        "status": "ok",
        "demo_mode": cfg.is_demo_mode(),
        "collections": ChromaStore().list_collections()
    }


@app.get("/")
def dashboard():
    return FileResponse(os.path.join(_DASHBOARD_DIR, "index.html"))
