<div align="center">
  <img src="assets/openrag-icon.svg" alt="OpenRAG application icon" width="104" height="104" />
  <h1>OpenRAG</h1>
  <p><strong>A document-grounded assistant built with RAG, tools, and observability.</strong></p>
</div>

OpenRAG is a full-stack application for uploading reference documents and
asking questions grounded in those documents. It combines a Vue 3 web client,
FastAPI, a LangChain/LangGraph agent, Qdrant vector search, Keycloak
authentication, an MCP tool server, and quality/operations instrumentation.

> **Development project:** this repository is not a production-ready security or
> privacy system. Review the security notes below before using sensitive data.

## Contents

- [Architecture](#architecture)
- [Request flows](#request-flows)
- [Project structure](#project-structure)
- [Technology and package guide](#technology-and-package-guide)
- [Prerequisites](#prerequisites)
- [Configuration](#configuration)
- [Run with Docker Compose](#run-with-docker-compose)
- [Run the application](#run-the-application)
- [Contributing](#contributing)
- [Prometheus and Grafana](#prometheus-and-grafana)
- [LangSmith tracing](#langsmith-tracing)
- [API endpoints](#api-endpoints)
- [Evaluation](#evaluation)
- [Known limitations and security notes](#known-limitations-and-security-notes)
- [Troubleshooting](#troubleshooting)

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[Vue 3 + Vite browser app]
    FE <-->|OIDC login with PKCE| KC[Keycloak<br/>OpenRAG login theme]

    FE -->|Authenticated multipart upload| API[FastAPI]
    FE -->|Chat + bearer token| API

    API -->|POST /RAG/upload| DB[(MySQL<br/>document metadata)]
    API -->|Publish ingestion task| RABBIT[(RabbitMQ<br/>Celery broker)]
    RABBIT --> CELERY[Celery worker]
    GCS[(Google Cloud Storage)] --> CELERY
    CELERY -->|Download PDF| GCS
    CELERY -->|PDF text, tables, OCR; blank pages skipped| LOAD[LangChain document loaders]
    LOAD --> CHUNK[1,000-character chunks<br/>100-character overlap]
    CHUNK --> EMB[Ollama embeddings<br/>nomic-embed-text]
    EMB --> Q[(Qdrant<br/>knowledge_base)]
    CELERY --> DB

    API -->|POST /RAG/chat| AUTH[JWT verification]
    AUTH --> IN[Input validation<br/>Guardrails + custom checks]
    IN --> PII[PII tokenization<br/>Redis vault, 5-minute TTL]
    PII <--> VAULT[(Encrypted Redis<br/>short-lived token mappings)]
    PII --> AGENT[LangChain agent<br/>Masks retrieved context]
    AGENT -->|Chat model requests| PORTKEY[Portkey gateway]
    PII -->|Restore only inside trusted tool calls| RETRIEVE[Qdrant dense retriever<br/>FlashRank reranking]
    PORTKEY --> MODEL[Configured LLM provider/model]
    RETRIEVE --> Q
    AGENT --> MCPCLIENT[MCP client]
    MCPCLIENT --> MCPSERVER[MCP server process]
    MCPSERVER --> MYSQL[(MySQL<br/>employee lookup)]
    AGENT <--> CHECKPOINT[(MongoDB<br/>conversation checkpoints)]
    AGENT --> OUT[Output validation and PII masking]
    OUT -->|Restore only for openrag-pii-access role| API
    API --> FE

    API -. Background evaluation .-> DEEPEVAL[DeepEval judges<br/>local Ollama]
    DEEPEVAL --> EVALDB[(MongoDB<br/>evaluation results)]

    API -. Redacted run metadata .-> LANGSMITH[LangSmith]
    PROM[Prometheus] -. Scrapes /metrics .-> API
    GRAF[Grafana dashboard] --> PROM
```

The diagram describes the current code paths. The MCP employee tool requires a
configured MySQL database; the other external services must also be running and
reachable using the settings below.

## Request flows

### 1. Sign-in

1. The browser initializes `keycloak-js` using the `VITE_KEYCLOAK_*` settings.
2. The frontend uses Keycloak's authorization-code flow with PKCE/S256.
3. For chat, the frontend obtains a current access token and sends it as a
   `Bearer` token.
4. FastAPI verifies chat tokens against the Keycloak realm's JWKS endpoint.

The browser client should be a **public** Keycloak client with Standard Flow and
PKCE/S256 enabled. Allow each frontend origin (normally `http://localhost:5173`
and `http://127.0.0.1:5173`) as a redirect URI and web origin, and add the
corresponding root URLs with trailing slashes to **Valid post logout redirect
URIs**. The browser client ID and backend realm settings must refer to the same
Keycloak setup.

### 2. Document ingestion

1. The frontend uploads a file to `POST /RAG/upload`.
2. `RAG/load_document.py` extracts PDF text and tables with PyMuPDF, using
   local Tesseract OCR for scanned pages; UTF-8 text files and `.docx` files use
   text loaders, and a legacy `.doc` file is rejected with a message to save it
   as `.docx`. Each PDF page logs its extraction status and character count.
   Structurally blank pages are logged and skipped; pages with content but no
   text after OCR fail the upload. A PDF with no extractable pages is rejected.
3. `RAG/chunker.py` splits extracted content into 1,000-character chunks with
   100-character overlap. Empty extraction is rejected instead of indexed.
4. `qdrantDb/qdrant_store.py` embeds chunks with Ollama's
   `nomic-embed-text` model and writes them to the configured Qdrant collection.
5. After the database commit, FastAPI publishes `chunking_task` to RabbitMQ.
   The Celery worker downloads the PDF from GCS, extracts and chunks it, and
   indexes the chunks asynchronously.

The retriever in `RAG/tools.py` uses `COLLECTION_NAME`, which defaults to
`knowledge_base`, so ingestion and retrieval use the same Qdrant collection.

### 3. Chat and retrieval

1. FastAPI authenticates the bearer token, validates the query, and replaces
   detected names and identifiers with request-scoped tokens before checkpointing.
2. Model middleware masks every message and tool result before the configured
   provider sees it. Tool middleware restores tokens only for local tool calls,
   then masks tool results before they are stored or sent back to the model.
3. Redis stores token mappings scoped to the authenticated user and thread for
   five minutes. Only users with the `openrag-pii-access` Keycloak role receive
   restored PII in the immediate chat response; others receive placeholders.
4. The agent in `agent/agent.py` uses `ChatOpenAI` and the Portkey gateway.
   Retrieved documents and MCP results are masked at the model boundary.
5. MongoDB stores masked LangGraph checkpoints and owner-scoped conversation
   records in `openrag.conversations`. Conversation history remains tokenized;
   previous stored messages are redacted on read and are not restored from an
   expired vault.
6. Retrieval and generation evaluations are scheduled as FastAPI background
   tasks and save their results in MongoDB.
7. The authenticated user can list and reopen their conversations through
   `GET /RAG/conversations` and `GET /RAG/conversations/{thread_id}`.

### 4. Monitoring and tracing

- **Prometheus** scrapes aggregate HTTP metrics from the API's `/metrics`
  endpoint. **Grafana** reads those metrics from Prometheus for dashboards.
- **LangSmith** traces the application/agent execution path for debugging.
  Input and output payloads are hidden by the backend configuration to avoid
  sending prompts and document content to the trace service.

These are complementary: Prometheus/Grafana show service-level traffic and
latency; LangSmith helps inspect individual AI runs and their steps.

## Project structure

| Path | Responsibility |
| --- | --- |
| `main.py` | Creates the FastAPI app, configures CORS, rate limiting, metrics, and routes. |
| `RAG/router.py` | Upload, chat, and authenticated conversation-history endpoints; orchestrates ingestion, agent execution, validation, and background evaluation. |
| `RAG/load_document.py` | Extracts text and tables from PDFs, OCRs scanned pages locally, and loads text/Word documents; fails clearly when extraction is empty. |
| `RAG/chunker.py` | Splits loaded documents into overlapping text chunks. |
| `RAG/models.py` | Pydantic request models, including the chat request. |
| `RAG/conversation_store.py` | Associates MongoDB conversation checkpoints with their authenticated owner and serves conversation history. |
| `RAG/tools.py` | Qdrant retrieval/reranking tool and MCP tool registration. |
| `RAG/standarragretrieval.py` | Standalone standard-RAG example; not the active API chat path. |
| `qdrantDb/qdrant_store.py` | Embeds and writes uploaded chunks to Qdrant. |
| `rabbit/celery_app.py` | Configures the RabbitMQ-backed Celery application. |
| `tasks/ingestion_tasks.py` | Downloads uploaded PDFs from GCS and performs asynchronous extraction, chunking, and Qdrant indexing. |
| `agent/agent.py` | Active LangChain agent setup, Portkey model configuration, and MongoDB checkpointer. |
| `agent/agent_old.py` | Older Ollama/Redis-cache agent implementation; not imported by the active router. |
| `mongoDb/mongo_connect.py` | MongoDB client and LangGraph checkpoint saver. |
| `MCP/mcp_client.py` | Discovers MCP tools and exposes them as LangChain tools. |
| `MCP/mcp_server.py` | Local stdio MCP server; currently includes an employee lookup tool backed by MySQL. |
| `database.py` | SQLAlchemy/MySQL engine and session factory used by the MCP server. |
| `keycloak/auth.py` | Validates bearer tokens and checks the `openrag-admin` realm role. |
| `keycloak/user_admin.py` | Role-protected user-management API backed by a server-side Keycloak service account. |
| `rag_security/` | Query validation, prompt-injection checks, provider-boundary PII masking, and the short-lived Redis token vault. |
| `rag_evaluation/` | Background retrieval and answer-quality evaluation plus the standalone hybrid retrieval benchmark. |
| `deepevals/evaluate_rag.py` | Separate evaluation example/scaffold; it is not called by the API route. |
| `frontend/` | Vue 3 chat and document-library UI, Keycloak integration, and API client. |
| `monitoring/` | Prometheus scrape configuration and provisioned Grafana dashboard. |
| `compose.yaml` | Local app and dependency services with persistent data volumes. |
| `Dockerfile` | Non-root FastAPI container image. |
| `frontend/Dockerfile` | Multi-stage Vue build and Nginx static web server. |
| `keycloak/realm-import/` | Starter Keycloak realm and browser client for local Compose runs. |
| `mysql/init/` | Empty employee lookup table schema for the local MySQL service. |
| `tests/` | Focused Python unit tests. |
| `assets/openrag-icon.svg` | OpenRAG project icon used in this README. |

## Technology and package guide

The Python dependencies are declared in `requirements.txt`; the browser
dependencies and scripts are declared in `frontend/package.json`.

| Packages | Role in OpenRAG |
| --- | --- |
| `fastapi`, `uvicorn`, `python-multipart`, `slowapi` | HTTP API, ASGI server, multipart document uploads, and per-IP rate limits. |
| `prometheus-fastapi-instrumentator` | Collects HTTP request metrics and exposes `/metrics` for Prometheus. |
| `langchain`, `langchain-core`, `langchain-community` | Agent/tool interfaces, message handling, document loaders, and integrations. |
| `langchain-openai`, `portkey-ai` | OpenAI-compatible chat client and Portkey gateway headers/configuration for the active agent, including semantic-cache settings. |
| `langchain-ollama` | Ollama embeddings and the local Ollama judge used by the evaluation modules. |
| `langchain-qdrant`, `qdrant-client` | Qdrant vector-store integration and client. |
| `langchain-text-splitters` | Recursive text splitting used during ingestion. |
| `langgraph-checkpoint-mongodb`, `pymongo` | Conversation checkpoints and MongoDB evaluation result storage. |
| `flashrank` | Reranks Qdrant search results in the document retriever. |
| `mcp` | MCP client/server protocol used to expose employee lookup as an agent tool. |
| `sqlalchemy`, `pymysql`, `pydantic-settings` | MySQL connection, SQL sessions, and typed database settings for the MCP server. |
| `langsmith` | LangChain/LangGraph run tracing. |
| `deepeval` | Retrieval relevance, answer relevance, and faithfulness evaluation. |
| `guardrails-ai` | Custom Guardrails validator integration for prompt-injection checks. |
| `PyJWT[crypto]` | JWT verification and Keycloak signing-key support. |
| `pydantic`, `httpx`, `anyio`, `python-dotenv` | Request/config validation, HTTP, async support, and `.env` loading. |
| `docx2txt` | Word document parsing. |
| `sentence-transformers`, `langchain-huggingface` | Embedding/demo dependencies; Hugging Face embeddings are used by the standalone RAG example, not the current upload path. |
| `langchain-classic` | Contextual-compression retriever support and the standalone chain example. |
| `redis` | Short-lived PII token vault for the active chat path; the old Redis cache in `agent/agent_old.py` is separate. |
| `presidio-analyzer`, `spacy` | Local named-entity and identifier detection before model calls. |
| `PyMuPDF`, `pytesseract`, `Pillow` | Local PDF layout/table extraction and scanned-page OCR. |
| `chromadb` | Alternative vector-store dependency; the active ingestion and retrieval paths use Qdrant. |
| `langchain-google-genai`, `langchain_gemini` | Alternative provider integrations; not imported by the current active agent. |
| `instructor` | Listed dependency; not currently imported by the active application path. |

`langchain-huggingface` supports the standalone example; `chromadb`, the
Google/Gemini provider packages, and
`instructor` are not currently used by the active application path. `langchain-classic`
is used by the active compression retriever as well as the standalone example.
These dependencies may be candidates for a future cleanup, but are retained here
to reflect the current manifest.

### Frontend packages

| Packages | Role |
| --- | --- |
| `vue` | Reactive component framework for the chat and knowledge-base UI. |
| `keycloak-js` | Browser sign-in, PKCE flow, and access-token refresh. |
| `@lucide/vue` | UI icons. |
| `vite`, `@vitejs/plugin-vue` | Frontend development server and production bundling. |
| `typescript`, `vue-tsc`, `@types/node` | TypeScript checking, Vue type checking, and Node type definitions for tooling. |

## Prerequisites

- Python and Node.js/npm installed.
- Docker Desktop (or Docker Engine with Compose) for the container stack.
- Reachable Qdrant, MongoDB, Keycloak, and Portkey/model-provider services.
- Ollama with `nomic-embed-text` available for document embeddings. The
  evaluation code also defaults to `qwen2.5:7b`.
- MySQL with the expected `employees` table if using the MCP employee lookup.

The main Compose file runs the app, Qdrant, MongoDB, MySQL, and Keycloak.
Ollama and the configured Portkey/model provider remain external services.

## Configuration

Create the backend environment file without overwriting an existing `.env`:

```powershell
Copy-Item .env.example .env -NoClobber
```

Then edit `.env` and set the service URLs and credentials for your environment.
The example contains placeholders, not working credentials. In particular:

- Set `UPLOAD_DIR` to a writable directory.
- Point `QDRANT_URL` at a local Qdrant instance and set `COLLECTION_NAME` to
  the collection used for document ingestion and retrieval (defaults to
  `knowledge_base`). Remote Qdrant hosts are rejected because stored chunks
  contain original document text.
- Set `OLLAMA_URL` to a trusted local Ollama endpoint. Remote hosts are rejected
  because original document text is sent there for embeddings.
- Configure `PORTKEY_GATEWAY_URL`, `LLM_PROVIDER`, `LLM_MODEL`, and
  `PROVIDER_API_KEY` for the active agent's model gateway.
- Set `MONGODB_URL` for conversation checkpoints and evaluation records.
- Configure `KEYCLOAK_URL`, `KEYCLOAK_REALM`, and `KEYCLOAK_CLIENT_ID`. The realm
  must match the one used by the frontend.
- To enable user administration, configure `KEYCLOAK_ADMIN_CLIENT_ID` and
  `KEYCLOAK_ADMIN_CLIENT_SECRET` for a confidential Keycloak service-account
  client. Keep the secret only in the backend `.env`.
- Set `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, and `DB_NAME` for the MCP
  employee lookup. The server requires these settings when it starts.
- Set `LANGSMITH_API_KEY` to enable export of traces to your LangSmith account.
  Keep `LANGSMITH_TRACING=true`; the backend hides inputs and outputs.
- `BACKEND_CORS_ORIGINS` is a comma-separated list. Its default permits local
  Vite development/preview origins.

Configure the frontend separately:

```powershell
Copy-Item frontend\.env.example frontend\.env -NoClobber
```

Set `VITE_API_BASE_URL`, `VITE_KEYCLOAK_URL`, `VITE_KEYCLOAK_REALM`, and
`VITE_KEYCLOAK_CLIENT_ID` in `frontend/.env`. The browser's Keycloak client
should be public, with Standard Flow and PKCE/S256 enabled. Do not put backend
secrets in frontend variables; Vite variables are delivered to the browser.

### OpenRAG Keycloak login theme

The custom `openrag` login theme is in `keycloak/themes/openrag`. To use it with
a Keycloak container, mount that folder at `/opt/keycloak/themes/openrag` and
restart Keycloak. In the Admin Console, select the realm, open **Realm
Settings → Themes**, choose **openrag** as the **Login theme**, and save. The
theme extends Keycloak's built-in login theme and preserves its authentication
flows and translations.

### Admin user management

The admin page manages users only in the configured Keycloak realm. To enable it:

1. In the `openrag` realm, create a confidential client such as `openrag-admin-api`
   with **Service accounts roles** enabled.
2. Assign its service account the `view-users`, `query-users`, and `manage-users`
   roles from the `realm-management` client.
3. Put that client ID and its secret in the backend `.env` as
   `KEYCLOAK_ADMIN_CLIENT_ID` and `KEYCLOAK_ADMIN_CLIENT_SECRET`.
4. Create the `openrag-admin` realm role and assign it to the trusted
   `openrag` realm user who should administer OpenRAG. The app shows the Users
   page only to users with this role; the API independently checks the role.

Admins can create users with a temporary password, update email/name and
enabled status, reset passwords, disable/enable accounts, or permanently delete
them after confirmation. The UI never exposes stored passwords. An admin cannot
disable or delete their own account, or disable/delete the last enabled
OpenRAG administrator.

## Run with Docker Compose

Docker Compose builds and runs the API and frontend along with Qdrant, MongoDB,
MySQL, and Keycloak. From the repository root:

```powershell
Copy-Item .env.example .env -NoClobber
# Edit .env and replace the example passwords and provider credentials.
docker compose up --build -d
docker compose ps
```

Open the frontend at `http://localhost:8081`; the API is at
`http://localhost:8000` and its interactive docs are at
`http://localhost:8000/docs`. Keycloak is at `http://localhost:8080`. On a
first start, Compose imports the `openrag` realm and its public
`openrag-frontend` client. Sign in to the Keycloak Admin Console with
`KEYCLOAK_ADMIN_USERNAME` and `KEYCLOAK_ADMIN_PASSWORD` from `.env`, switch to
the `openrag` realm, and create a user before signing in to OpenRAG.

For document uploads, install Tesseract OCR and the English language data, then
install the local spaCy model used for person-name recognition:

```powershell
python -m spacy download en_core_web_sm
```

Generate a Fernet key and set `PII_VAULT_ENCRYPTION_KEY` in `.env` before
starting the API. The Redis vault refuses to store detected PII without it:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The Compose realm import defines `openrag-pii-access`; assign that role only to
users permitted to receive restored PII. Existing Keycloak realms may need the
role added manually. When running the API outside Compose, set
`REDIS_URL=redis://localhost:6379/0`,
`QDRANT_URL=http://localhost:6333`, and
`OLLAMA_URL=http://localhost:11434`. Set `TESSERACT_CMD` in `.env` if
Tesseract is not on `PATH`. For document
uploads, run Ollama on the host and pull the embedding model with
`ollama pull nomic-embed-text`. Leave `OLLAMA_URL` pointing to
`http://host.docker.internal:11434` when using Compose. Chat also requires a
working Portkey/model-provider configuration in `.env`; the example API key is
a placeholder and will not authorize requests.
The MySQL employee table is created empty on the first database initialization.
To use the employee lookup tool, populate it with your own permitted test data.

Compose binds published ports to localhost for local development. Named volumes
preserve uploads and database/vector-store data. Stop services with
`docker compose down`; remove the volumes as well only when intentionally
discarding that data:

```powershell
docker compose down
# Destructive: also removes the persistent application data.
docker compose down -v
```

This is a local development stack, not a production deployment. Do not expose
it publicly; change all default passwords, configure TLS and managed secrets,
and review the security limitations before deployment.

## Run the application

### Backend (PowerShell)

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

The `0.0.0.0` bind lets the Prometheus container reach the API through
`host.docker.internal`; use it only on a trusted development machine/network.
The API is available at `http://localhost:8000`, with interactive docs at
`http://localhost:8000/docs`.

### Frontend

In a second terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). Keep the API, frontend,
Keycloak, Qdrant, MongoDB, and configured model provider running in their
respective terminals/services.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, checks, and pull
request guidance. Report vulnerabilities privately as described in
[SECURITY.md](SECURITY.md), not in public issues.

## Prometheus and Grafana

Start the backend first, then open a PowerShell terminal in the repository root
and set a local Grafana administrator password:

```powershell
$env:GF_SECURITY_ADMIN_PASSWORD = "choose-a-strong-local-password"
docker compose -f monitoring\compose.yaml up -d
```

The stack is bound to the local machine:

- Grafana: `http://localhost:3000` (user `admin`; password is the value you set).
- Prometheus: `http://localhost:9090`.
- Grafana datasource and the **OpenRAG API** dashboard are provisioned
  automatically from `monitoring/grafana/`.
- Prometheus scrapes `host.docker.internal:8000/metrics` every 15 seconds using
  `monitoring/prometheus/prometheus.yml`.

In Grafana, open **Dashboards → OpenRAG → OpenRAG API**. The dashboard shows
request rate, 5xx rate, p95 request latency, and request rate by route.

Stop the containers while preserving their data with:

```powershell
docker compose -f monitoring\compose.yaml down
```

The named volumes retain Prometheus and Grafana data. `docker compose down -v`
also deletes those volumes.

For a non-Docker setup, configure Prometheus to scrape the API's `/metrics`
endpoint and add that Prometheus server as a Grafana Prometheus datasource.

## LangSmith tracing

The chat and upload handlers are decorated with LangSmith tracing, and the
active agent uses LangChain components that can produce child runs. Set
`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, and optionally
`LANGSMITH_PROJECT=openrag` in the backend `.env`. The backend sets
`LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` before importing
the application, so trace payloads are redacted; do not disable this for
sensitive documents without an approved data-handling policy.

LangSmith traces are distinct from Prometheus metrics: traces help investigate
individual agent/tool runs, while Prometheus/Grafana help monitor aggregate API
behavior.

## API endpoints

| Method | Path | Purpose | Authentication |
| --- | --- | --- | --- |
| `GET` | `/` | Basic API health response. | None |
| `POST` | `/RAG/upload` | Uploads a document for parsing, chunking, and indexing. | No auth dependency is currently applied to this route. |
| `POST` | `/RAG/chat` | Answers questions using the uploaded-document knowledge base. | Keycloak bearer token required. |
| `GET` | `/RAG/conversations` | Lists the authenticated user's saved conversations. | Keycloak bearer token required. |
| `GET` | `/RAG/conversations/{thread_id}` | Loads messages from one of the authenticated user's saved conversations. | Keycloak bearer token required; other users' conversations return 404. |
| `GET` | `/admin/users` | Search/list users in the configured realm. | `openrag-admin` role and configured service-account client required. |
| `POST` | `/admin/users` | Create a user with a temporary password. | `openrag-admin` role and configured service-account client required. |
| `PATCH` | `/admin/users/{user_id}` | Update email/name or enabled status. | `openrag-admin` role and configured service-account client required. |
| `PUT` | `/admin/users/{user_id}/password` | Reset a user's password. | `openrag-admin` role and configured service-account client required. |
| `DELETE` | `/admin/users/{user_id}` | Permanently delete a user after UI confirmation. | `openrag-admin` role and configured service-account client required. |
| `GET` | `/metrics` | Prometheus metrics emitted by FastAPI instrumentation. | None; keep the API private or restrict access at the network layer. |

Uploads are rate-limited to 15 requests per minute per IP, chat to 5, and
conversation-history reads to 30. Conversation history is available across
devices for conversations created after this feature is deployed. Older
checkpoints have no verified user-owner association and are not exposed in the
account history.

## Celery + RabbitMQ
use this command to create a worker before the fastapi starts in different terminal
celery -A rabbit.celery_app worker --loglevel=info --pool=solo

## Evaluation

After a chat response, FastAPI schedules retrieval and generation evaluation as
background tasks. The evaluator modules use DeepEval with an Ollama judge and
write scores/reasons to the `openrag` MongoDB database:

- Retrieval: contextual relevance.
- Generation: faithfulness and answer relevance.

The chat evaluators receive masked queries, answers, and retrieval context.
`tests/test_pii_vault.py` covers PII tokenization, reversible request scoping,
role gating, and preserving non-PII retrieval terms. `tests/test_document_ingestion.py`
covers clean PDFs, table text preservation, OCR fallback, blank-page skipping,
stamp/signature handling, and empty-scan rejection.
`tests/test_hybrid_retrieval_benchmark.py` covers the benchmark's BM25, reciprocal
rank fusion, and retrieval metric helpers.
`tests/test_pii_quality.py` verifies entity-specific and relationship-aware
evaluation thresholds. PII vault tests also verify that repeated values reuse
their request token while different people receive distinct tokens.

Run the controlled dense-only versus BM25+dense benchmark with the same chunks,
queries, reranker setting, and evaluation cutoff:

```powershell
.\.venv\Scripts\python.exe rag_evaluation\hybrid_retrieval_benchmark.py rag_evaluation\hybrid_retrieval_example.json
```

Use a sanitized, labeled corpus and compare retrieval/generation scores for
masked versus unmasked baselines before changing recognizer thresholds; do not
use live customer data for that comparison.

The separate `deepevals/evaluate_rag.py` file is a draft evaluation example and
is not called by the API. It references application symbols that are not
defined in that file, so treat it as a scaffold rather than a ready-to-run test.

## Known limitations and security notes

- **Keep upload controls enforced.** `POST /RAG/upload` requires a valid
  Keycloak bearer token. Continue applying file-size limits and document
  validation before exposing the service publicly.
- **Uploads append to one collection.** `qdrantDb/qdrant_store.py` adds chunks
  to the existing `COLLECTION_NAME` collection and only creates it when it is
  missing, so a later upload no longer removes previously indexed documents.
  Re-uploading the same file is rejected as a duplicate and there is no endpoint
  for deleting a single document yet.
- **Keep secrets out of Git.** Use `.env.example` for placeholders and keep real
  credentials in an ignored `.env`. If a real `.env` has already been committed,
  ignoring it does not remove it from Git history. Rotate any credentials that
  have ever been committed before making this repository public; removing the
  file from the latest version does not erase historical copies.
- **PII recognition needs deployment validation.** The chat boundary uses local
  Presidio/spaCy recognition plus explicit identifier patterns, with mappings
  stored in Redis for five minutes. Assign `openrag-pii-access` only to users
  authorized to receive restored PII. Configure Redis with authentication/TLS
  in production and keep `REDIS_URL` private. No recognizer catches every
  sensitive value; validate false-positive/false-negative rates on a
  representative, sanitized corpus.
- **OCR requires local dependencies.** The API image installs Tesseract and the
  English language data. For other languages, install the matching Tesseract
  data and set `TESSERACT_LANG`; pages containing images or other content that
  remain unreadable after OCR fail the upload with an explicit error. Truly
  blank pages are warned about and skipped.
- **Keep embeddings and source storage trusted.** Document text is embedded
  from the original content and stored in Qdrant to preserve search quality.
  The application rejects remote `OLLAMA_URL` and `QDRANT_URL` values;
  embeddings and vector storage must use trusted local services. Configure
  encryption, access controls, and retention for MongoDB, uploaded files, and
  backups.
  Existing checkpoints created before this change may contain raw data and
  should be migrated or removed before production use.
- **Restrict observability endpoints.** The monitoring setup is for local
  development. Add authentication/network restrictions and retention policies
  before exposing Prometheus, Grafana, or metrics endpoints outside localhost.
- **Use data controls for external services.** Model providers, Portkey, and
  LangSmith may process data according to their configuration and policies.
  Never use real customer data until those controls have been reviewed.
- **Compose is a local development stack, not production deployment
  configuration.** TLS, managed credentials, backups, tenant isolation,
  migrations, and production-grade authorization still need to be designed.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Frontend cannot reach the API | Verify the backend is listening on port 8000 and `VITE_API_BASE_URL` points to it. |
| Browser reports a CORS error | Add the frontend origin to `BACKEND_CORS_ORIGINS` and restart FastAPI. |
| Chat returns `401` | Verify Keycloak URL/realm, token issuer, client settings, and that the browser is signed in. |
| Chat cannot retrieve uploaded documents | Confirm Qdrant is reachable and `COLLECTION_NAME` matches the collection used during upload. |
| Upload fails during parsing | Check that the selected file is supported and the required loader dependencies are installed. |
| Grafana dashboard says “No data” | Ensure the API is running, `/metrics` responds, Prometheus target status is `UP`, and Docker can reach `host.docker.internal:8000`. |
| No LangSmith traces appear | Check `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, network access, and the selected LangSmith project. |
| MCP tool setup fails | Check MySQL environment settings and that the MCP server can import `database.py` and reach the `employees` table. |

## License

This project is licensed under the [MIT License](LICENSE).
