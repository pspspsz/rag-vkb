"""text2vec Embedding 服务封装"""
from sentence_transformers import SentenceTransformer


class EmbeddingService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._model = None
        return cls._instance

    def load(self, model_name: str = "shibing624/text2vec-base-chinese", device: str = "cpu"):
        if self._model is None:
            self._model = SentenceTransformer(model_name, device=device)
        return self

    @property
    def model(self):
        if self._model is None:
            raise RuntimeError("EmbeddingService not loaded. Call .load() first.")
        return self._model

    def embed(self, texts):
        """返回 embedding 向量。单字符串返回 list[float]，多字符串返回 list[list[float]]"""
        single = isinstance(texts, str)
        if single:
            texts = [texts]
        result = self.model.encode(texts, normalize_embeddings=True).tolist()
        return result[0] if single else result
