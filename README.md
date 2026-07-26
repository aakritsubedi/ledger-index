## 1. Initialize Python project using UV
```sh
# Initilize the project
uv init chat-with-pdf 

# Open the project
cd chat-with-pdf
code .
```

## Setup FastAPI and health endpoint

1. Add FastAPI dependencies
```sh
uv add "fastapi[standard]"
```

2. Create a folder structure
```
# Create necessary folder
mkdir -p app/api app/core

# Create filest
touch app/__init__.py app/api/__init__.py app/core/__init__.py
touch app/main.py app/api/health.py
```

3. Your project should now look like this:
```sh
pdf-chat/
├── pyproject.toml
├── uv.lock
└── app/
    ├── __init__.py
    ├── main.py          # FastAPI application instance
    ├── api/
    │   ├── __init__.py
    │   └── health.py    # Health check router
    └── core/
        └── __init__.py  # For future config (like LLM keys, paths)
```

4. Create an `health` endpoint and initialize the application

5. Run the development server 
```sh
uv run uvicorn app.main:app --reload

## Output
❯ uv run uvicorn app.main:app --reload
INFO:     Will watch for changes in these directories: ['/Users/aakritsubedi/Desktop/chat-with-pdf']
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [6404] using WatchFiles
INFO:     Started server process [6408]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
```

6. Open and test
[http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)
```json
{
  "status": "OK",
  "message": "Server is healthy",
  "data": {
    "status": "HEALTHY",
    "message": "Server is healthy"
  }
}
```

## Setup Document handling endpoints

For this project, I am saving data to a SQLite database for simplicity. In app/db.py, write a simple connector and a migration runner. Hook this into main.py so pending migrations run when the app loads.

All document-specific database interactions should be managed separately in the models directory. Create dedicated functions for tasks such as fetching the list of documents, adding documents, and related operations.

Then create a document endpoint that allows users to upload PDFs, save them in a local directory, and maintain a record in the database. This offloads the heavy processing to background tasks.

The background tasks are supposed to read the list of all pending documents and process them through the following steps.

## Query a processed batch over WebSocket

Connect to:

```text
ws://localhost:8000/api/v1/batches/{batch_id}/query
```

Send one or more query messages on the same connection:

```json
{"request_id":"optional-client-id","query":"How much did I spend on groceries in July 2026?"}
```

Plain-text WebSocket messages are also accepted when request correlation is not needed.

The server sends `query.accepted`, `step.started`, and `step.completed` events for
date identification, metadata lookup, knowledge retrieval, computation, and answer
generation. The terminal event for a successful request is `answer`. Each event has
the same `request_id`, allowing multiple requests to be correlated by the client.

If language-model answer generation is unavailable, the server emits `step.failed`
and still returns an `answer` generated from the deterministic computed totals.

## API reference

See [docs/api-reference.md](docs/api-reference.md) for the full endpoint and response catalog intended for frontend integration.

## AI provider configuration

Set `AI_PROVIDER` in your environment to choose the LLM backend:

- `AI_PROVIDER=openrouter`
  - Uses `OPENROUTER_API_KEY`
  - Optionally set `OPENROUTER_MODEL` to force a specific OpenRouter model
  - If `OPENROUTER_MODEL` is not set, the app searches OpenRouter free text models
- `AI_PROVIDER=openai`
  - Uses `OPENAI_API_KEY`
  - Requires `OPENAI_MODEL`
  - Skips the OpenRouter free-model lookup entirely and sends requests directly to the OpenAI API

If `AI_PROVIDER` is omitted, the app defaults to `openrouter`.
