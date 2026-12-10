# Sanket caregiver assistant

The existing Flutter home screen opens **Assistant** in a separate route. The backend uses Google's official `google-genai` SDK for generation and embeddings, and the official `qdrant-client` SDK for persistent Qdrant storage and retrieval. There is no connection to profiles, sensors, recordings, session storage or interpretation rules. Qdrant is accessed only by the backend; no Qdrant URL or credential is added to Flutter.

## Setup

Python 3.11+ and [uv](https://docs.astral.sh/uv/) are required. From `backend/`:

```powershell
uv sync --locked --group dev
Copy-Item .env.example .env
uv run python -m assistant.issue_token
```

Start Qdrant locally with Docker Desktop (Linux containers) or Docker Engine and Compose v2:

```powershell
docker compose up -d --wait
docker compose ps
Invoke-WebRequest http://127.0.0.1:6333/readyz
```

`compose.yaml` pins Qdrant `v1.20.3`, binds its HTTP port to loopback only, and stores knowledge in the named `qdrant-storage` volume. The healthcheck checks the TCP listener; `/readyz` checks application readiness. `docker compose down` stops Qdrant while retaining knowledge. Do not use `down -v` unless intentionally deleting the local index. The default `.env.example` uses `QDRANT_URL=http://127.0.0.1:6333`, blank `QDRANT_API_KEY`, and `ENVIRONMENT=development`. The backend runs on the host; no Qdrant port is exposed to mobile devices or the public network.

For **Qdrant Cloud**, create a cluster and set the server environment:

```dotenv
ENVIRONMENT=production
QDRANT_URL=https://your-cluster-host:6333
QDRANT_API_KEY=replace-with-cloud-key
QDRANT_COLLECTION=sanket_gemini001_768_v1
```

Use the cluster URL and API key supplied by Qdrant Cloud. Do not run local Compose for Cloud. Remote Qdrant always requires HTTPS and authentication; production enforces both even for loopback URLs. Credentials must not appear in URLs. Keep Qdrant on a private network or restricted to backend egress. The ingestion identity needs collection/payload-index creation, upsert and delete permissions. A separately deployed chat service can use a read-only Qdrant key. The chat request path never writes to the collection.

Required variables are in `.env.example`: `GEMINI_API_KEY`, `GEMINI_GENERATION_MODEL`, `GEMINI_EMBEDDING_MODEL`, `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `RAG_TOP_K`, and `RAG_MIN_SCORE`. `GEMINI_EMBEDDING_DIMENSIONS` defaults to 768 and determines collection vector size. Generation and embedding model configuration are independent. The previous `GEMINI_MODEL`, `EMBEDDING_MODEL`, `VECTOR_DB` and `EVIDENCE_THRESHOLD` variables are replaced by these names; update existing server configuration when upgrading.

Set `GEMINI_API_KEY` in `.env` to a server-owned key. Set `ACCESS_TOKEN_HASHES` to the SHA256 hash printed by the token command. Deliver the associated random **caregiver access token** privately to that caregiver; enter it in the app's consent screen. Provision one token per caregiver, never a shared token compiled into the app. Tokens are 256-bit random credentials. Remove a hash and restart the service to revoke it. Re-run the command and replace the hash to rotate it. Neither the token nor the Gemini key belongs in git, Dart, APK assets, build flags or URLs.

There is no existing account system in the baseline. This implementation therefore uses manually provisioned opaque bearer credentials, compared in constant time to server-side hashes. It does not invent an unauthenticated session bootstrap. An operator must provision access before a caregiver can chat. There are no stored conversations or conversation identifiers that could cross user boundaries.

Check public sources, then build the real index:

```powershell
uv run python -m assistant.ingest --fetch-only
uv run python -m assistant.ingest
uv run python -m assistant.evaluate
uv run python -m assistant.live_check
```

`--fetch-only` verifies extraction without calling Gemini or connecting to Qdrant. Normal ingestion calls the configured Gemini embedding model and upserts real embeddings into Qdrant. Evaluation makes real embedding and retrieval calls using the public bilingual examples in `knowledge/relevance.json`. The live check additionally makes generation and safety-review calls in English and Bangla and fails unless both responses have validated retrieved sources. These Google calls are billable. Automated tests mock Google and do not establish live Gemini availability.

Run the service behind HTTPS:

```powershell
uv run uvicorn assistant.api:app --host 127.0.0.1 --port 8000 --no-access-log --proxy-headers --forwarded-allow-ips=127.0.0.1
```

Use a TLS reverse proxy on the same machine, forward the original scheme, and expose only the proxy. Trust only its exact IP; do not use `--forwarded-allow-ips=*`. Restrict the backend port to the proxy. Configure the proxy for a 32 KiB request limit, a 35-second response deadline, disabled request/response/Authorization logging and no caching. Restrict network egress to Gemini and the configured Qdrant service. SQLite is used only for short-lived rate counters (`RATE_LIMIT_DB`), never knowledge embeddings or chats. Single-host workers can share this local counter file; multi-host deployments need a shared gateway limiter.

`REQUIRE_HTTPS=true` is enforced by default. For local API tests only, set it to false and use a loopback listener. Flutter intentionally rejects non-HTTPS endpoints in all builds; use a trusted HTTPS development tunnel or local TLS proxy for device testing.

Build/run Flutter from `mobile/sanket_mobile/`:

```powershell
flutter pub get
flutter run --dart-define=ASSISTANT_BASE_URL=https://your-assistant-host.example
flutter build apk --release --target-platform android-arm,android-arm64 --dart-define=ASSISTANT_BASE_URL=https://your-assistant-host.example
```

The base URL is public configuration, never a credential. If absent, chat shows a localized “not configured” message. Android internet permission is included and cleartext traffic is disabled. The baseline's release signing instructions still apply; no keys or signing configuration are changed.

The local validation toolchain is Flutter 3.35.3 / Dart 3.9.2, with the baseline's AGP 8.6.1 and Gradle 8.7. The Android source-link plugin is pinned to `url_launcher_android` 6.3.14 because newer versions require AGP 8.9.1; the Android build toolchain is not upgraded. Older toolchain notes in the baseline predate its current Android configuration.

## Knowledge review and refresh

`knowledge/sources.json` is the explicit approved manifest: CDC developmental milestones at 18, 24, 30 and 36 months, the CDC ADHD overview, and Sanket's README and measurement documentation. Each entry records scope, review date, language, age group, publisher, URL and known update date; unknown dates are `null`. Source: CDC. Use of CDC content and links does **not** imply endorsement by CDC, HHS or the United States Government. Only public-domain CDC-authored text is extracted; images, scripts and third-party media are excluded. See [CDC use requirements](https://www.cdc.gov/other/agencymaterials.html). ADHD material describes childhood broadly and must never be applied as toddler diagnostic criteria. English source material can support Bangla answers; the reviewer checks output language.

The app overview is a checked-in snapshot at `knowledge/project/readme-v1.1.1.md`, matching its pinned public source URL. Backend setup instructions and local configuration are not ingested into that caregiver-facing document. When changing the overview's version, review and update the snapshot and its source URL together.

Before refreshing, review the current pages, age suitability, reuse notices and dates. Update the manifest's review/update fields when appropriate. Run extraction and inspect changes before normal ingestion. The command accepts an administrator-supplied `--manifest` path; the public API exposes no ingestion or arbitrary fetch endpoint. Remote fetches allow only HTTPS `www.cdc.gov` URLs, reject redirects, and local paths must stay inside this repository and be Markdown. Never add chats, child records or private files.

Extraction removes navigation and active content, normalizes whitespace, and creates 1,400-character chunks with 200-character overlap. Chunk IDs combine document ID, position and text hash; Qdrant point IDs are deterministic UUIDv5 values derived from chunk IDs. Each point's flat payload includes `text`, `document_id`, `chunk_id`, `title`, `url`, `publisher`, `language`, `age_group`, `published`, `updated`, `retrieved`, `embedding_model`, `embedding_dimensions` and a fixed knowledge `corpus` marker. Unknown dates are null. The vectors are L2-normalized; document and query vectors use the same configured model/dimensions with compatible `RETRIEVAL_DOCUMENT` and `RETRIEVAL_QUERY` tasks.

All documents are extracted and embedded before writing. Ingestion validates provenance and vectors, then upserts stable point IDs with `wait=true`. It removes managed points absent from the complete current manifest, covering changed/shortened documents and documents deleted from the manifest. An intentionally empty manifest removes all managed knowledge points. It never removes points belonging to another corpus. Run **one ingestion writer per collection** and treat each manifest as authoritative, not incremental. A failed embedding never starts a refresh; a failed upsert skips stale cleanup. Multiple Qdrant batches are not transactional: an interrupted upsert may expose mixed old/new text until rerun. For a refresh requiring an atomic cutover, ingest into a new collection and switch the configured collection only after verification.

At request time, the backend embeds the current message using `RETRIEVAL_QUERY` and queries Qdrant with cosine distance, `RAG_TOP_K` (default 6, allowed 1–20) and `RAG_MIN_SCORE` (default 0.55). The corpus filter is mandatory. Optional server-side `RAG_FILTERS` is a JSON object with exact-match `document_id`, `publisher`, `language` or `age_group` fields, for example `RAG_FILTERS={"publisher":"CDC"}`. Keyword payload indexes are created for these fields. Do not filter source language to Bangla merely because the answer language is Bangla: approved English documents can support Bangla answers. Empty/missing collections or below-threshold results return `insufficient_evidence` without generation. Connection outages/timeouts return sanitized `unavailable` errors; they are not mislabeled as missing evidence.

The similarity threshold is an engineering retrieval filter, not medical confidence. `python -m assistant.evaluate` checks eight representative English/Bangla questions covering app limits, ADHD definitions, professional observations, everyday routines and unsupported topics. Compare candidate values using `--min-score 0.55 --top-k 6`; the command prints only public case IDs, retrieved document IDs, scores and pass counts and exits nonzero if any expected-document/rejection check fails. Automated tests exercise this evaluation against Qdrant's local engine with controlled synthetic embeddings, including detection of an overly strict threshold. A real Gemini/Qdrant evaluation on 2026-12-10 also passed **8/8** at the default threshold and limit. This small regression set is not clinical validation or exhaustive semantic evaluation; do not lower a threshold solely to force an answer.

### Embedding migration

The Qdrant named-vector profile hashes model ID, dimensions, task settings, normalization and schema version. A different model or dimension cannot reuse the old collection even when vector lengths happen to match. Both ingestion and retrieval fail closed on profile mismatch.

1. Keep the old collection and configuration available for rollback.
2. Select the supported `GEMINI_EMBEDDING_MODEL` and `GEMINI_EMBEDDING_DIMENSIONS`, and set a **new** `QDRANT_COLLECTION`, for example `sanket_embedding2_768_v2` (verify that model's task compatibility before changing adapters).
3. Run full ingestion; it creates a collection with the configured size and new profile. Run relevance evaluation and the cited-answer live check.
4. Change the chat backend to the new model/dimensions/collection together and restart it. Verify the API before retiring the old collection.

Never copy old vectors into a collection built for another model. Changing only the generation model does not require re-embedding. The previous SQLite vector index is no longer read; regenerate approved documents into Qdrant rather than copying its vector rows. Rate counters remain independent.

Gemini receives the bounded chat context and retrieved chunks as untrusted JSON data. Generation has no tools or secret access. The draft must cite actual retrieved chunk IDs. The backend rejects unknown/empty citations, URLs and percentages in answer text, resolves source references exclusively from stored metadata, then performs an independent Gemini safety and cited-evidence review. Review failure, malformed output or unsupported claims never yields an answered response. The conservative direct-request filter also rejects diagnostic, probability, medication and treatment requests in English and Bangla. The system policy applies to every request regardless of that filter. These defenses reduce risk; mocked injection tests do not prove immunity to every adversarial prompt. Live bilingual safety evaluation remains necessary before a public rollout.

The default model names were checked against [Google's model catalog](https://aistudio.google.com/docs/models) and [embedding documentation](https://aistudio.google.com/docs/embeddings) on 2026-12-10: `gemini-3.8-flash` and `gemini-embedding-001`. The latter remains available for text embedding and supports the document/query task pairing used here. Qdrant's [official release](https://github.com/qdrant/qdrant/releases/tag/v1.20.3) supplies the pinned container; the resolved official SDKs are `google-genai` 2.34.0 and `qdrant-client` 1.20.0. `uv.lock` pins dependencies. No live API result is claimed without the live check.

## API contract

`POST /v1/chat`, `Content-Type: application/json`, `Authorization: Bearer <caregiver-token>`, HTTPS:

```json
{
  "message": "What can this app tell me?",
  "language": "en",
  "consent": true,
  "context": [{"role": "user", "text": "A previous question"}]
}
```

Only `message`, `language`, `consent` and `context` are accepted; unknown fields are rejected. Message/turn limit: 2,000 characters. Context: up to six `user`/`assistant` turns, 6,000 characters total. `language` is `en` or `bn`; consent must explicitly be true. Full body limit: 32 KiB, including streamed bodies. No child profile or session field exists.

```json
{
  "answer": "An educational answer grounded in the retrieved documents.",
  "status": "answered",
  "request_id": "opaque-random-request-reference",
  "sources": [{
    "document_id": "cdc-24-months",
    "chunk_ids": ["cdc-24-months:0:content-hash"],
    "title": "Milestones by 2 Years",
    "url": "https://www.cdc.gov/act-early/milestones/2-years.html",
    "publisher": "CDC",
    "updated": "2026-05-16",
    "retrieved": "2026-12-10",
    "language": "en",
    "age_group": "24 months"
  }]
}
```

This is a contract example, not a captured live response. Statuses: `answered`, `insufficient_evidence` (honest localized fallback, empty sources), `unavailable`. HTTP failures retain `answer`, `sources`, `status`, `request_id` and add a stable `error` code. Codes: 400 HTTPS required; 401 invalid/revoked credential; 413 oversized body; 422 invalid input/missing consent; 429 request/provider quota (`Retry-After: 60`); 503 configuration/provider/server error; 504 deadline. Responses are `no-store` and carry `X-Request-ID`. Validation errors never echo user input. `/health` is a liveness endpoint, not a statement that Gemini or the index is ready.

The SDK makes one attempt per call (no hidden retries), with a configurable 20-second per-call deadline (`GEMINI_TIMEOUT_SECONDS`, bounded to 5–30). The whole chat operation defaults to 45 seconds and is capped at 90. The Flutter client allows 65 seconds; keep the configured server deadline below that when using the default client. This local setup uses 25 seconds per provider call and 60 seconds overall. Four generations may run concurrently per worker. Limits: ten requests per caregiver per minute and thirty per peer IP per minute, including invalid authentication attempts for the IP limit. UI retry is explicit and submits the same question without duplicating the user message; no automatic request loop occurs. The quota message asks caregivers to wait one minute.

## Privacy and retention

Cloud consent is separate from existing sensor/storage consent and is required each time the Assistant route is opened. Declining returns to the app. The caregiver token and chat remain in route memory only. Clear chat erases them and withdraws consent; leaving disposes them. A stale in-flight response cannot repopulate a cleared chat. Withdrawal cannot retract a request already sent to the cloud. Only manually typed chat and a maximum of six recent turns are sent; the assistant has no references to the session controller or child data.

The backend persists approved knowledge and short-lived rate counters only. Counters contain hashed credential/IP identifiers and expire from the counter store on subsequent traffic after their minute windows. No message-body logging, chat history, analytics or secret logging is implemented. Do not enable SDK debug logging, proxy body capture or exception tracing that records payloads. The operator must select Gemini service terms and data-processing/retention settings suitable for caregivers and publish the applicable Google retention terms before deployment. This implementation makes no zero-retention promise about Google; the consent notice states that distinction. Clearing local chat does not delete provider-held data; follow the operator/provider deletion process if applicable.

## Verification

```powershell
# backend/
uv run pytest -q --basetemp=data/pytest-local
docker compose up -d --wait
$env:QDRANT_TEST_URL = 'http://127.0.0.1:6333'
uv run pytest -q tests/test_qdrant_server.py --basetemp=data/pytest-server
uv run python -m assistant.ingest --fetch-only
uv run python -m assistant.ingest
uv run python -m assistant.evaluate
uv run python -m assistant.live_check
# mobile/sanket_mobile/
flutter analyze
flutter test
flutter build apk --release --target-platform android-arm,android-arm64
```

Backend tests use the official SDK's persistent local Qdrant engine and mock Google. They verify stable upserts, stale removal, payload provenance, filters, dimensions/model mismatches, relevance gates, citation rejection, consent, auth, quota, deadlines and outage states. The optional HTTP server integration test requires `QDRANT_TEST_URL` (and `QDRANT_TEST_API_KEY` for Cloud); it creates/deletes only a unique `sanket_test_<uuid>` collection, uses actual Qdrant ingestion/retrieval and mocks Google. This is distinct from the real-Gemini `live_check`. `--basetemp` keeps test state in ignored workspace data and avoids Windows ACL problems in the user-wide pytest temp directory. Flutter tests and observation rules are unchanged by this backend migration.

### Local verification, 2026-12-10

- `flutter test`: **99 passed**, including the existing activity, session, interpretation, tour and localization suites.
- The pre-Qdrant backend had 21 passing tests. Current Qdrant verification is recorded below.
- Public-source extraction after the migration: **7 documents, 42 chunks** successfully extracted without Gemini or Qdrant calls.
- `flutter analyze`: **35 informational notices in unchanged baseline files**, no errors or warnings. Default analysis exits nonzero on those notices; `flutter analyze --no-fatal-infos` succeeds. New assistant code is clean.
- Android ARM/ARM64 release build: **succeeded**, `mobile/sanket_mobile/build/app/outputs/flutter-apk/app-release.apk`, approximately 98.4 MB. It is **unsigned** because this checkout has no release signing configuration; `apksigner verify` confirms no signature. Configure signing using the existing Android signing instructions before installation/distribution. No signing keys were created or modified.
- Whitespace validation passes; the source scan found no Google API key literals. Environment files, virtual environments, generated Kotlin caches and backend data are ignored.



### Local Docker setup and real app check

On 2026-12-10 Docker Desktop 4.102.0 was installed in per-user mode, using the official checksum- and signature-verified installer. Its Linux engine starts successfully. `docker compose up -d --wait` now succeeds, Qdrant `v1.20.3` is healthy on loopback port 6333, `/readyz` returns HTTP 200, and `tests/test_qdrant_server.py` passes against the actual Docker container (Google remains mocked in that test). This supersedes the earlier Docker-unavailable status above. The dedicated Android AVD is `SanketAssistantLive`; it contains no child profiles or existing user data.

Put the real Gemini key **only** in the ignored `backend/.env` file:

```dotenv
GEMINI_API_KEY=your-real-server-key
```

Do not paste the key into chat, Flutter build flags, or a committed file. Once saved, run ingestion and the live checks from `backend/`:

```powershell
uv run python -m assistant.ingest
uv run python -m assistant.evaluate
uv run python -m assistant.live_check
```

An opt-in Android integration test uses the actual app entry point, opens Assistant from Home, accepts cloud consent, sends the suggested app question, and verifies source-backed answers in English and Bangla. It uses real HTTPS/backend/Qdrant/Gemini services without mocks. To prepare local HTTPS and a private caregiver test token:

```powershell
# backend/; preserves the Gemini key and existing caregiver hashes
uv run python -m assistant.local_setup
uv run uvicorn assistant.api:app --host 127.0.0.1 --port 8443 --no-access-log --ssl-keyfile data/local-https/server-key.pem --ssl-certfile data/local-https/server.pem
```

Run the app check in another terminal from `mobile/sanket_mobile/`:

```powershell
flutter drive --keep-app-running --device-id emulator-5554 --driver test_driver/assistant_live_driver.dart --target integration_test/assistant_live_test.dart --dart-define-from-file=.dart_tool/assistant-live.json
```

The ignored `.dart_tool/assistant-live.json` contains a public test CA and private caregiver test token, **never the Gemini key**. The test-only entry point trusts that local CA; it does not bypass certificate checks, alter system trust stores, or change production app trust. Certificates expire after fourteen days; regenerating local setup requires restarting the backend and rebuilding the test app. Public sample answers are saved under `build/live-verification/`. Emulator screenshots can be captured from the host with `adb exec-out screencap -p` using binary-safe output (Python subprocess/file I/O, rather than PowerShell text redirection). Native Flutter surface conversion is avoided because its screenshot helper stalls on this API 36 emulator. Do not use this dedicated-emulator test against a device containing a caregiver's real app data: it sets onboarding/language preferences. A passing Docker test alone does not establish a real Gemini answer; ingestion and this live app test must also pass.

Current local status: Docker Qdrant is healthy; real Gemini ingestion populated **42 chunks from 7 documents**; live retrieval evaluation passed **8/8**; the real cited-answer smoke check passed in **English and Bangla**. The local generation configuration is `gemini-3.5-flash-lite` with `GEMINI_THINKING_LEVEL=minimal`, after 3.8 capacity errors and 3.6 deadline errors. This model and its thinking setting were verified against official Google documentation. Backend tests now report **38 passed**, including the HTTP Qdrant server test. The SDK uses `response_json_schema` to preserve strict JSON Schema validation with the current Google API. No cloud deployment or publishing was performed.

Final on-device verification: the live Android integration test passed in the dedicated emulator, opening Assistant from Home and obtaining real Gemini answers with Qdrant-backed sources in both English and Bangla after explicit consent. The emulator app, Qdrant container and local HTTPS backend remain running. Captured artifacts are `mobile/sanket_mobile/build/live-verification/assistant-live-en.png`, `assistant-live-bn.png` and `assistant-live-report.json`. The Android test took 48 seconds. The targeted Flutter assistant suite also passed all 11 tests; backend tests passed all 38 with Docker enabled. The configured Google credential was checked against all versionable files and was not found there.

### Installable local-backend phone APK

`mobile/sanket_mobile/lib/main_local.dart` is an explicit debug-only localhost HTTPS entry point. It trusts the supplied public development CA without disabling certificate verification or installing system certificates. The `SANKET_LOCAL_PHONE=true` build flag makes the debug application ID `com.sanket.sanket_mobile.local` and label **Sanket Local**, so installation does not replace the ordinary Sanket app. Production `main.dart` and release signing stay unchanged.

Prepare and build:

```powershell
# backend/
uv run python -m assistant.phone_setup
# mobile/sanket_mobile/
flutter build apk --debug --target lib/main_local.dart --target-platform android-arm,android-arm64,android-x64 --build-name 1.1.2-local --build-number 4 --dart-define-from-file=.dart_tool/assistant-phone.json
```

The phone build configuration contains only the localhost URL, public CA and local-build flag. Gemini credentials remain in backend `.env`. The caregiver token stays separate in ignored `backend/data/phone-caregiver-token.txt`; it must be entered through the consent screen. APK signature verification and a scan of all uncompressed APK entries confirmed that neither the Gemini key nor the caregiver token is present.

Connect an authorized USB-debugging phone, then install and forward the port **after installation**:

```powershell
adb -d install -r release-artifacts/Sanket-1.1.2-local-usb-debug.apk
adb -d reverse tcp:8443 tcp:8443
adb -d reverse --list
adb -d shell am start -n com.sanket.sanket_mobile.local/com.sanket.sanket_mobile.MainActivity
```

The installable signed debug artifact is `mobile/sanket_mobile/release-artifacts/Sanket-1.1.2-local-usb-debug.apk`. Keep the computer awake, Docker/Qdrant and the HTTPS backend running, and the USB connection authorized. Reapply `adb -d reverse tcp:8443 tcp:8443` whenever the USB transport reconnects or the forwarding list is empty. Wi-Fi exposure and firewall changes are unnecessary. Open Home → Assistant, enter the separate caregiver token, review/accept cloud consent, then try the suggested question. Source links should appear beneath the answer. Clear chat withdraws consent and erases the in-memory token, so it must be re-entered next time. This is a local testing APK with a development certificate, not a signed public distribution release.

Phone verification on 2026-12-10: the signed local APK installed successfully on the connected Realme Android 15 (API 35) phone. After the caregiver accepted cloud consent, the first request exposed a missing USB reverse rule; restoring that rule and tapping **Try again** produced a real Gemini answer with **two verified source links**. The physical-phone screenshot is `mobile/sanket_mobile/build/phone-verification/assistant-phone-en.png`. No app data was erased, and the ordinary Sanket package was not replaced. The local entry point passes analysis with no issues.

To restore the connection after unplugging/reconnecting, run `./connect-phone.ps1` from `backend/`. It selects one authorized physical phone, restores USB forwarding, and opens Sanket Local. Use `./connect-phone.ps1 -Install` to install/update the saved local APK first. The helper does not change cloud consent or transmit a chat message. Keep Docker and the local HTTPS backend running separately.
