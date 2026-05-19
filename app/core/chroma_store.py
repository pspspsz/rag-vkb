"""ChromaDB 客户端 — 支持持久化和内存两种模式"""
import chromadb
from typing import List, Dict, Any, Optional


class ChromaStore:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._client = None
            cls._instance._collections = {}
        return cls._instance

    def init(self, demo_mode: bool = True, persist_path: str = "./chroma_data",
             collection_names: Optional[List[str]] = None):
        if demo_mode:
            self._client = chromadb.EphemeralClient()
        else:
            self._client = chromadb.PersistentClient(path=persist_path)

        for name in (collection_names or []):
            try:
                self._collections[name] = self._client.get_collection(name)
            except Exception:
                self._collections[name] = self._client.create_collection(name)
        return self

    def get_collection(self, name: str):
        if name not in self._collections:
            raise KeyError(f"Collection '{name}' not found. Available: {list(self._collections.keys())}")
        return self._collections[name]

    def upsert(self, collection_name: str, ids: List[str], embeddings: List[List[float]],
               documents: List[str], metadatas: Optional[List[Dict]] = None):
        col = self.get_collection(collection_name)
        col.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas or [{}] * len(ids))

    def query(self, collection_name: str, query_embedding: List[float], n_results: int = 10,
              where: Optional[Dict] = None) -> Dict[str, Any]:
        col = self.get_collection(collection_name)
        return col.query(query_embeddings=[query_embedding], n_results=n_results, where=where)

    def delete(self, collection_name: str, ids: List[str]):
        col = self.get_collection(collection_name)
        col.delete(ids=ids)

    def count(self, collection_name: str) -> int:
        return self.get_collection(collection_name).count()

    def list_collections(self) -> List[str]:
        return list(self._collections.keys())
