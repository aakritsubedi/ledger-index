# Bank Statement Analyzer

This repository contains both applications:

- `api/` — FastAPI backend
- `web/` — Next.js frontend

Each application maintains its own `.gitignore` and dependency files.

## Run both applications

Install the API and web dependencies first:

```sh
(cd api && uv sync)
(cd web && pnpm install)
```

Then start both development servers from the repository root:

```sh
./dev.sh
```

The frontend runs at <http://localhost:3000> and the API runs at
<http://localhost:8000>. Stop both with `Ctrl+C`.
