"""Explicit, administrator-only ingestion. Never called by the chat endpoint."""
import argparse
import asyncio
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from .config import Settings
from .gemini import Gemini
from .retrieval import VectorStore, chunks, chunk_id

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).resolve().parents[1] / "knowledge" / "sources.json"


def extract_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("script,style,nav,header,footer,aside,form,figure,.related-pages,.cdc-page-bottom"):
        node.decompose()
    main = soup.select_one("main")
    if main is None:
        raise ValueError("missing main content; review source extraction")
    # CDC metadata and navigation outside main are intentionally excluded.
    return " ".join(main.stripped_strings)


async def ingest(manifest=MANIFEST, *, fetch_only=False):
    settings = Settings()
    sources = json.loads(Path(manifest).read_text(encoding="utf-8"))
    if len({source["document_id"] for source in sources}) != len(sources):
        raise ValueError("Duplicate document identifier in manifest")
    documents = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        for source in sources:
            if source.get("reviewed") is not True:
                raise ValueError("unreviewed source")
            if "path" in source:
                path = (ROOT / source["path"]).resolve()
                if not path.is_relative_to(ROOT) or path.suffix != ".md":
                    raise ValueError("invalid local source")
                text = path.read_text(encoding="utf-8")
            else:
                url = urlparse(source["url"])
                if url.scheme != "https" or url.hostname != "www.cdc.gov":
                    raise ValueError("unapproved remote source")
                response = await client.get(source["url"])
                response.raise_for_status()
                if len(response.content) > 2_000_000:
                    raise ValueError("source too large")
                text = extract_html(response.text)
            if len(text.strip()) < 100:
                raise ValueError("empty source extraction")
            metadata = {key: source[key] for key in ["document_id", "title", "url", "publisher", "updated", "language", "age_group"]}
            metadata["published"] = source.get("published")
            metadata["retrieved"] = date.today().isoformat()
            documents.append((metadata, chunks(text)))
    if fetch_only:
        print(f"Validated extraction: {len(documents)} documents, {sum(len(c) for _, c in documents)} chunks. No embeddings or index written.")
        return
    gateway = Gemini(settings)
    store = VectorStore(settings)
    try:
        rows = []
        for metadata, pieces in documents:
            for position, text in enumerate(pieces):
                rows.append(dict(id=chunk_id(metadata["document_id"], position, text), text=text,
                                 metadata=metadata, vector=await gateway.embed(text, document=True)))
        await store.sync(rows)
        print(f"Indexed {len(rows)} chunks from {len(documents)} approved documents.")
    finally:
        await gateway.close()
        await store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--fetch-only", action="store_true", help="Validate sources without Gemini credentials")
    args = parser.parse_args()
    asyncio.run(ingest(args.manifest, fetch_only=args.fetch_only))
