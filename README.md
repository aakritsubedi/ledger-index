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