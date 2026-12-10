import hashlib
import math
import uuid
from qdrant_client import AsyncQdrantClient, models

CORPUS = "sanket-approved-v1"
METADATA = ("document_id", "title", "url", "publisher", "language", "age_group", "published", "updated", "retrieved")
FILTER_FIELDS = {"document_id", "publisher", "language", "age_group"}


class KnowledgeUnavailable(RuntimeError):
    """Sanitized failure; never includes connection URLs, tokens or payloads."""


class EmbeddingProfileMismatch(ValueError):
    pass


def chunks(text: str, size: int = 1400, overlap: int = 200) -> list[str]:
    text = " ".join(text.split())
    return [text[i:i + size] for i in range(0, len(text), size - overlap) if text[i:i + size].strip()]


def chunk_id(document_id: str, position: int, text: str) -> str:
    return f"{document_id}:{position}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"


def point_id(cid: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "sanket:knowledge:" + cid))


def normalized(vector: list[float], dimensions: int) -> list[float]:
    if len(vector) != dimensions or not all(math.isfinite(v) for v in vector):
        raise ValueError("Invalid embedding dimensions or values")
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        raise ValueError("Zero embedding")
    return [v / norm for v in vector]


class VectorStore:
    """Backend-only Qdrant adapter; no request path writes chat or child records."""
    def __init__(self, settings, *, client=None):
        self.settings = settings
        self.collection = settings.qdrant_collection
        self.dimensions = settings.gemini_embedding_dimensions
        self.model = settings.gemini_embedding_model
        profile = f"v1:{self.model}:{self.dimensions}:RETRIEVAL_DOCUMENT:RETRIEVAL_QUERY:l2"
        self.vector_name = "gemini_" + hashlib.sha256(profile.encode()).hexdigest()[:24]
        self.client = client or AsyncQdrantClient(url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None, timeout=settings.qdrant_timeout, prefer_grpc=False)

    async def _check_collection(self, *, create=False):
        if not await self.client.collection_exists(self.collection):
            if not create:
                return False
            await self.client.create_collection(self.collection, vectors_config={
                self.vector_name: models.VectorParams(size=self.dimensions, distance=models.Distance.COSINE)})
            for field in ("corpus", "document_id", "publisher", "language", "age_group"):
                await self.client.create_payload_index(self.collection, field,
                    field_schema=models.PayloadSchemaType.KEYWORD, wait=True)
        info = await self.client.get_collection(self.collection)
        vectors = info.config.params.vectors
        vector = vectors.get(self.vector_name) if isinstance(vectors, dict) else None
        if vector is None or vector.size != self.dimensions or vector.distance != models.Distance.COSINE:
            raise EmbeddingProfileMismatch("Embedding profile changed. Rebuild into a NEW QDRANT_COLLECTION.")
        return True

    async def sync(self, rows: list[dict]):
        """Authoritative full-manifest upsert then stale removal; one writer at a time.

        Extraction/embedding and validation finish first. A failed upsert skips pruning.
        A multi-batch refresh is not atomic; rerunning repairs an interrupted refresh.
        """
        points, seen = [], set()
        for row in rows:
            if row["id"] in seen:
                raise ValueError("Duplicate chunk identifier")
            seen.add(row["id"])
            metadata = {k: row["metadata"].get(k) for k in METADATA}
            if any(not metadata[k] for k in METADATA if k not in {"published", "updated"}):
                raise ValueError("Missing provenance")
            points.append(models.PointStruct(id=point_id(row["id"]),
                vector={self.vector_name: normalized(row["vector"], self.dimensions)},
                payload={**metadata, "text": row["text"], "chunk_id": row["id"],
                    "embedding_model": self.model, "embedding_dimensions": self.dimensions, "corpus": CORPUS}))
        try:
            await self._check_collection(create=True)
            for start in range(0, len(points), 64):
                await self.client.upsert(self.collection, points=points[start:start + 64], wait=True)
            current_ids = [point.id for point in points]
            stale = models.Filter(must=[models.FieldCondition(key="corpus", match=models.MatchValue(value=CORPUS))],
                must_not=[models.HasIdCondition(has_id=current_ids)] if current_ids else None)
            await self.client.delete(self.collection, points_selector=models.FilterSelector(filter=stale), wait=True)
        except EmbeddingProfileMismatch:
            raise
        except Exception:
            raise KnowledgeUnavailable("Knowledge refresh unavailable") from None

    async def search(self, vector: list[float], threshold=None, limit=None, filters=None) -> list[dict]:
        vector = normalized(vector, self.dimensions)
        threshold = self.settings.rag_min_score if threshold is None else threshold
        limit = self.settings.rag_top_k if limit is None else limit
        filters = self.settings.rag_filters if filters is None else filters
        if not 0 <= threshold <= 1 or not 1 <= limit <= 20 or any(k not in FILTER_FIELDS for k in filters):
            raise ValueError("Invalid retrieval settings")
        conditions = [models.FieldCondition(key="corpus", match=models.MatchValue(value=CORPUS))]
        conditions.extend(models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in filters.items())
        try:
            if not await self._check_collection():
                return []
            result = await self.client.query_points(self.collection, query=vector, using=self.vector_name,
                query_filter=models.Filter(must=conditions), limit=limit, score_threshold=threshold,
                with_payload=True, with_vectors=False)
            return [dict(id=p.payload["chunk_id"], text=p.payload["text"], score=p.score,
                         metadata={k: p.payload.get(k) for k in METADATA}) for p in result.points]
        except EmbeddingProfileMismatch:
            raise
        except Exception:
            raise KnowledgeUnavailable("Knowledge retrieval unavailable") from None

    async def close(self):
        await self.client.close()
