"""Explicit, billable live smoke check. Run after ingestion with configured credentials."""
import asyncio
import uuid
from .config import Settings
from .contracts import ChatRequest
from .gemini import Gemini
from .retrieval import VectorStore
from .service import ChatService


async def main():
    settings = Settings()
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("replace-"):
        raise SystemExit("Live check unavailable: configure a real server-side GEMINI_API_KEY first.")
    gateway = Gemini(settings)
    store = VectorStore(settings)
    try:
        service = ChatService(gateway, store)
        for language, question in [("en", "What can Sanket tell me?"), ("bn", "সংকেত অ্যাপ আমাকে কী জানাতে পারে?")]:
            response = await service.chat(ChatRequest(message=question, language=language, consent=True), uuid.uuid4().hex)
            if response.status != "answered" or not response.sources:
                raise SystemExit(f"Live {language} check did not produce a grounded answer; inspect the index and evidence threshold.")
            print(f"Live {language} check passed: source-backed Gemini answer, request {response.request_id}")
    finally:
        await gateway.close()
        await store.close()


if __name__ == "__main__":
    asyncio.run(main())
