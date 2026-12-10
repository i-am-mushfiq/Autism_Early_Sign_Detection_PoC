"""Opt-in HTTP Qdrant integration; uses a unique disposable test collection."""
import os
import uuid
from unittest.mock import AsyncMock
from types import SimpleNamespace

import pytest

from assistant.config import Settings
from assistant.retrieval import VectorStore
from assistant.service import ChatService
from test_assistant import ROW, gateway, request


@pytest.mark.skipif(not os.environ.get("QDRANT_TEST_URL"), reason="Set QDRANT_TEST_URL for a running Docker/Cloud Qdrant server")
async def test_real_qdrant_server_ingestion_query_upsert_prune_and_citations(monkeypatch, tmp_path):
    import assistant.ingest as ingestion
    import json
    from test_assistant import META
    settings = Settings(_env_file=None, qdrant_url=os.environ["QDRANT_TEST_URL"],
        qdrant_api_key=os.environ.get("QDRANT_TEST_API_KEY", ""),
        qdrant_collection="sanket_test_" + uuid.uuid4().hex, gemini_embedding_dimensions=2)
    store = VectorStore(settings)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([dict(META, reviewed=True, path="README.md")]), encoding="utf-8")
    external = gateway()
    external.close = AsyncMock()
    # Actual HTTP Qdrant; only Google is mocked. Also exercises the real ingestion command path.
    monkeypatch.setattr(ingestion, "Settings", lambda: settings)
    monkeypatch.setattr(ingestion, "Gemini", lambda _: external)
    monkeypatch.setattr(ingestion, "VectorStore", lambda _: SimpleNamespace(sync=store.sync, close=AsyncMock()))
    try:
        await ingestion.ingest(manifest)
        count = (await store.client.count(store.collection)).count
        await ingestion.ingest(manifest)
        assert (await store.client.count(store.collection)).count == count
        retrieved = await store.search([1., 0.])
        external.generate.return_value = external.generate.return_value.model_copy(update={"chunk_ids": [retrieved[0]["id"]]})
        assert (await ChatService(external, store).chat(request(), "server-test")).status == "answered"
        await store.sync([ROW])
        assert (await store.client.count(store.collection)).count == 1
        await store.sync([])
        assert (await ChatService(external, store).chat(request(), "empty")).status == "insufficient_evidence"
    finally:
        # Exact unique collection created by this test only; never a configured knowledge collection.
        await store.client.delete_collection(settings.qdrant_collection)
        await store.close()
