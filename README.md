# Banking RAG

Banking RAG includes a Vue 3 web client for the FastAPI document ingestion and
authenticated chat endpoints.

## Run the API

Configure the backend environment as required by the existing services, including
`UPLOAD_DIR`, Keycloak, and the LLM/vector database settings. Install the Python
requirements and start the API:

```powershell
python -m pip install -r requirements.txt
python main.py
```

The API listens on `http://localhost:8000` by default. The chat endpoint requires
a Keycloak bearer token. Chat input is limited to five requests per minute per IP.
Document uploads accept TXT, PDF, DOC and DOCX files and are limited to five
requests per minute per IP. Uploads are ingested into the configured vector store.

## Run the web client

```powershell
Set-Location frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

Set `VITE_API_BASE_URL`, `VITE_KEYCLOAK_URL`, `VITE_KEYCLOAK_REALM`, and
`VITE_KEYCLOAK_CLIENT_ID` in `frontend/.env`. The Keycloak client used by the
browser must be a public client with Standard Flow enabled, PKCE/S256 enabled,
and the web client's exact origin allowed as a redirect URI and web origin.
If those variables are omitted, the client uses the local backend settings:
`http://localhost:8080`, realm `banking_realm`, and public client ID
`banking-rag-frontend`. Do not use the backend's confidential `fastapi-app`
client in the browser.
The API validates tokens using its `KEYCLOAK_URL` and `KEYCLOAK_REALM` settings.
Configure its `KEYCLOAK_CLIENT_ID` and the Keycloak client/token settings for
your deployment.

The API's `BACKEND_CORS_ORIGINS` setting is a comma-separated list of allowed
web-client origins. It defaults to Vite's local development and preview origins
on both `localhost` and `127.0.0.1`.
Set it to the deployed web origin(s) in production; do not use `*` with
credentials. Build the client with `npm run build` and serve `frontend/dist`
from a static web server configured to serve `index.html` for the application
route.

The API currently has no endpoint for listing or deleting ingested files.
Accordingly, the web client displays the uploads made during the current page
session rather than implying it can retrieve a complete server-side file list.
