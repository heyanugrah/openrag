# Contributing

Thanks for helping improve OpenRAG. Please open an issue before making a large
or behavior-changing contribution so the scope can be agreed on.

## Development setup

1. Install Python 3.11 or newer, Node.js 22, and Docker Compose.
2. Copy `.env.example` to `.env` and replace the example values you need.
3. Start the supporting services with `docker compose up -d qdrant mongodb mysql keycloak`.
4. Install the Python requirements and run the API as described in the README.
5. In `frontend/`, run `npm ci` followed by `npm run dev`.

The Compose stack imports the `openrag` Keycloak realm on first startup. Create
a user in that realm using the Keycloak Admin Console to sign in. The model
provider and Ollama embedding model must be configured separately for document
ingestion and chat.

## Checks

Before submitting a pull request, run the focused Python tests and frontend
build:

```powershell
python -m unittest discover -s tests
Set-Location frontend
npm ci
npm run build
```

Keep changes focused, add tests for new behavior, and update the README when
setup or runtime behavior changes. Never commit `.env` files, credentials,
uploaded documents, or generated model data.

## Pull requests

- Explain the problem and the behavior changed.
- Include the commands used to validate the change.
- Call out configuration changes, migration needs, and known limitations.
