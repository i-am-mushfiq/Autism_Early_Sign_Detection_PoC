import json
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from qdrant_client import AsyncQdrantClient

from assistant.config import Settings
from assistant.retrieval import VectorStore, KnowledgeUnavailable, EmbeddingProfileMismatch, point_id
from test_assistant import ROW, META, gateway, request, api_client
from assistant.service import ChatService
from assistant.evaluate import evaluate, CASES
from types import SimpleNamespace


@pytest.fixture
async def store(tmp_path):
    settings = Settings(_env_file=None, gemini_embedding_dimensions=2)
    store = VectorStore(settings, client=AsyncQdrantClient(path=str(tmp_path / "qdrant")))
    yield store
    await store.close()


async def test_stable_upserts_and_removal_of_changed_and_deleted_documents(store):
    deleted = dict(ROW, id="deleted-doc:0", metadata=dict(META, document_id="deleted-doc"))
    await store.sync([ROW, deleted])
    await store.sync([ROW, deleted])
    assert (await store.client.count(store.collection)).count == 2
    assert len(await store.search([1., 0.])) == 2
    changed = dict(ROW, id="new-content-hash", text="Updated approved text")
    await store.sync([changed])
    result = await store.search([1., 0.])
    assert [r["id"] for r in result] == [changed["id"]]
    assert (await store.client.count(store.collection)).count == 1
    assert point_id(changed["id"]) == point_id(changed["id"])
    await store.sync([])
    assert await store.search([1., 0.]) == []


async def test_payload_provenance_filters_and_limits(store):
    await store.sync([ROW, dict(ROW, id="second", metadata=dict(META, publisher="Sanket", language="bn", age_group="18 months"))])
    assert len(await store.search([1., 0.], limit=1)) == 1
    assert len(await store.search([1., 0.], filters={"publisher": "CDC"})) == 1
    assert len(await store.search([1., 0.], filters={"language": "bn", "age_group": "18 months"})) == 1
    assert await store.search([1., 0.], filters={"document_id": "absent"}) == []
    points, _ = await store.client.scroll(store.collection)
    payload = points[0].payload
    assert {"text", "document_id", "chunk_id", "title", "url", "publisher", "language", "age_group", "published", "updated", "retrieved", "embedding_model", "embedding_dimensions"} <= payload.keys()
    with pytest.raises(ValueError):
        await store.search([1., 0.], filters={"child_name": "private"})


async def test_model_and_dimension_changes_require_new_collection(store):
    await store.sync([ROW])
    for update in [{"gemini_embedding_model": "another-model"}, {"gemini_embedding_dimensions": 3}]:
        changed = VectorStore(store.settings.model_copy(update=update), client=store.client)
        with pytest.raises(EmbeddingProfileMismatch):
            await changed.sync([dict(ROW, vector=[1.] * changed.dimensions)])
        with pytest.raises(EmbeddingProfileMismatch):
            await changed.search([1.] * changed.dimensions)
    assert (await store.client.count(store.collection)).count == 1


async def test_empty_collection_skips_generation_and_outage_is_not_missing_evidence(store, tmp_path):
    external = gateway()
    result = await ChatService(external, store).chat(request(), "r")
    assert result.status == "insufficient_evidence"
    external.generate.assert_not_awaited()
    store.client.collection_exists = AsyncMock(side_effect=RuntimeError("PRIVATE connection details"))
    service = ChatService(external, store)
    with pytest.raises(KnowledgeUnavailable, match="Knowledge retrieval unavailable"):
        await service.chat(request(), "r")
    with api_client(tmp_path, service) as client:
        from test_assistant import TOKEN
        result = client.post("/v1/chat", json=request().model_dump(), headers={"Authorization": "Bearer " + TOKEN})
        assert result.status_code == 503
        assert result.json()["error"] == "knowledge_unavailable"
        assert result.json()["status"] == "unavailable"
        assert "PRIVATE" not in result.text


async def test_invalid_vectors_and_failed_upsert_never_prune_existing_data(store):
    await store.sync([ROW])
    for vector in [[0., 0.], [float("nan"), 1.], [1.]]:
        with pytest.raises(ValueError):
            await store.sync([dict(ROW, vector=vector)])
    delete = store.client.delete
    store.client.delete = AsyncMock(wraps=delete)
    store.client.upsert = AsyncMock(side_effect=RuntimeError("PRIVATE server data"))
    with pytest.raises(KnowledgeUnavailable):
        await store.sync([dict(ROW, id="changed")])
    store.client.delete.assert_not_awaited()
    assert (await store.client.count(store.collection)).count == 1


@pytest.mark.parametrize("options", [
    {"qdrant_url": "http://remote.example:6333"},
    {"qdrant_url": "https://remote.example"},
    {"environment": "production"},
    {"qdrant_url": "http://user:secret@localhost:6333"},
    {"rag_top_k": 0}, {"rag_min_score": 2}, {"rag_filters": {"child_name": "x"}},
])
def test_remote_and_production_security_and_retrieval_settings(options):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **options)


def test_cloud_configuration_is_separate_from_client_credentials():
    settings = Settings(_env_file=None, environment="production", qdrant_url="https://cluster.example:6333", qdrant_api_key="server-test-key")
    assert settings.qdrant_url.startswith("https://")


def test_configuration_errors_never_echo_backend_credentials():
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, environment="production", gemini_api_key="PRIVATE-GEMINI-KEY", qdrant_api_key="PRIVATE-QDRANT-KEY")
    assert "PRIVATE" not in str(error.value)


async def test_relevance_gate_on_representative_bilingual_questions(store):
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    await store.sync([dict(ROW, id=doc_id, metadata=dict(META, document_id=doc_id), vector=vec)
        for doc_id, vec in [("sanket-readme", [1., 0.]), ("cdc-adhd-about", [-1., 0.]), ("cdc-24-months", [0., 1.])]])
    vectors = {}
    for case in cases:
        expected = case["expected_document_ids"]
        if not expected:
            vector = [.5, -.8660254]  # Similarity 0.5 is deliberately below the 0.55 gate.
        elif "sanket-readme" in expected:
            vector = [.8, .6]
        elif "cdc-adhd-about" in expected:
            vector = [-.8, .6]
        else:
            vector = [0., 1.]
        vectors[case["question"]] = vector
    external = SimpleNamespace(embed=AsyncMock(side_effect=lambda text: vectors[text]))
    results = await evaluate(external, store, cases)
    assert len(results) == 8 and all(row["passed"] for row in results)
    store.settings.rag_min_score = .95
    assert not all(row["passed"] for row in await evaluate(external, store, cases))
