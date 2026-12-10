import asyncio
import hashlib
import uuid
from httpx import TimeoutException
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from google.genai.errors import APIError
from .config import Settings
from .contracts import ChatRequest, ChatResponse
from .gemini import Gemini
from .retrieval import VectorStore, KnowledgeUnavailable, EmbeddingProfileMismatch
from .security import RateLimiter, authenticate
from .service import ChatService

UNAVAILABLE = {"en": "The assistant is temporarily unavailable. Please try again later.",
               "bn": "সহায়ক এখন সাময়িকভাবে অনুপলব্ধ। পরে আবার চেষ্টা করুন।"}


def create_app(settings=None, service=None):
    settings = settings or Settings()
    limiter = RateLimiter(settings.rate_limit_db)
    slots = asyncio.Semaphore(4)

    @asynccontextmanager
    async def lifespan(app):
        gateway = None
        store = None
        if service is not None:
            app.state.service = service
        elif settings.gemini_api_key and settings.access_token_hashes:
            gateway = Gemini(settings)
            store = VectorStore(settings)
            app.state.service = ChatService(gateway, store)
        else:
            app.state.service = None
        yield
        if gateway:
            await gateway.close()
        if store:
            await store.close()

    app = FastAPI(title="Sanket caregiver assistant", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    def error(request, code, status):
        return JSONResponse(status_code=status, content={"answer": UNAVAILABLE[getattr(request.state, "language", "en")],
            "sources": [], "status": "unavailable", "error": code,
            "request_id": request.state.request_id}, headers={
                "Cache-Control": "no-store", "X-Request-ID": request.state.request_id,
                **({"Retry-After": "60"} if status == 429 else {})})

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        if request.url.path == "/v1/chat":
            if settings.require_https and request.url.scheme != "https":
                return error(request, "https_required", 400)
            # Use only the trusted socket peer; configure proxy trust narrowly at deployment.
            ip = request.client.host if request.client else "unknown"
            ip_hash = hashlib.sha256(ip.encode()).hexdigest()
            if not limiter.allow("ip:" + ip_hash, 30):
                return error(request, "rate_limit", 429)
            authorization = request.headers.get("authorization", "")
            token = authorization[7:] if authorization.startswith("Bearer ") else ""
            identity = authenticate(token, settings.access_token_hashes)
            if identity is None:
                return error(request, "unauthorized", 401)
            if not limiter.allow("user:" + identity, 10):
                return error(request, "rate_limit", 429)
            # Bound streamed and chunked bodies too, before Pydantic parses them.
            body = bytearray()
            async def collect():
                async for chunk in request.stream():
                    body.extend(chunk)
                    if len(body) > 32768:
                        raise ValueError("body too large")
            try:
                await asyncio.wait_for(collect(), timeout=5)
            except ValueError:
                return error(request, "request_too_large", 413)
            except asyncio.TimeoutError:
                return error(request, "timeout", 504)
            request._body = bytes(body)
        try:
            response = await call_next(request)
        except Exception:
            # Do not log exceptions which may contain SDK request bodies or credentials.
            response = error(request, "server_error", 503)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # FastAPI's default validation output may echo private input. Never return it.
        return error(request, "invalid_request", 422)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/v1/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest, request: Request):
        request.state.language = payload.language
        if app.state.service is None:
            return error(request, "not_configured", 503)
        try:
            async with asyncio.timeout(settings.request_timeout):
                async with slots:
                    return await app.state.service.chat(payload, request.state.request_id)
        except (TimeoutError, TimeoutException):
            return error(request, "timeout", 504)
        except (KnowledgeUnavailable, EmbeddingProfileMismatch):
            return error(request, "knowledge_unavailable", 503)
        except APIError as exc:
            if exc.code == 504:
                return error(request, "timeout", 504)
            return error(request, "rate_limit" if exc.code == 429 else "upstream_error", 429 if exc.code == 429 else 503)
        except Exception:
            return error(request, "upstream_error", 503)

    return app


app = create_app()
