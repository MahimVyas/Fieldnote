# Fieldnote

[![CI](https://github.com/MahimVyas/Fieldnote/actions/workflows/ci.yml/badge.svg)](https://github.com/MahimVyas/Fieldnote/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-multi--agent-111827)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Render](https://img.shields.io/badge/Render-ready-46E3B7?logo=render&logoColor=black)
![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)

**Fieldnote is a production-ready, multi-agent research workbench built with LangChain, LangGraph, FastAPI, and React 19.** Ask a technical or scientific question and Fieldnote fans out specialist agents across the live internet — pulling real scholarly papers and open-access PDFs, YouTube videos with timestamped transcripts, official documentation, web articles, and your own uploaded files — then returns a citation-grounded evidence brief streamed in real time.

No mock data, no demo mode, and zero fake fallbacks.

---

## Architecture

```
                         ┌──▶ Paper & PDF Agent       (arXiv, OpenAlex, Crossref, Semantic Scholar + pypdf)
                         │
Question ──▶ Planner ────┼──▶ YouTube & Transcript    (Live YouTube search + youtube-transcript-api)
            (LangChain)  │                                                                                ──▶ Reviewer ──▶ Synthesizer ──▶ SQLite
                         ├──▶ Docs & Web Agent        (Tavily / SearXNG / DuckDuckGo + Wikipedia + BS4)                   (LangChain LLM)
                         │
                         └──▶ Document Reader Agent   (Uploaded .pdf, .md, .txt files)
```

Everything is orchestrated as a compiled **`langgraph.graph.StateGraph`** with parallel fan-out/fan-in and streamed to the React UI via **Server-Sent Events (`GET /api/runs/{id}/events`)**.

### Key Capabilities

- **Real scholarly papers & PDF extraction** — Searches arXiv, OpenAlex, Crossref, and Semantic Scholar concurrently, resolves direct open-access PDF links, and parses real PDF text with `pypdf`.
- **Real YouTube videos & transcripts** — Searches live YouTube results without requiring a YouTube API key, renders video thumbnails and durations, and pulls real timestamped transcripts via `youtube-transcript-api`.
- **Technical documentation & open-web retrieval** — Uses Tavily or SearXNG when configured, or keyless DuckDuckGo (`ddgs`) + Wikipedia out of the box, enriched with clean HTML article extraction via BeautifulSoup.
- **Upload your own files** — Upload `.pdf`, `.md`, or `.txt` documents directly through the UI; the Document Reader agent searches them alongside live web results.
- **Multi-provider LangChain synthesis** — Automatically selects the first configured provider: **OpenRouter → OpenAI → Anthropic → Google Gemini → Ollama**. Without an API key, Fieldnote still runs all real retrieval agents and produces a clean, citation-locked extractive brief directly from the fetched sources.
- **Crisp UI with affectUI (Clean)** — Built with React 19, TypeScript, Vite, and free self-contained components from [affectUI](https://www.affectui.com) (`clean` style: hairline shadows, subtle motion, zero CSS bloat), installed via the shadcn registry (`frontend/components.json`).
- **One-click Render hosting** — Includes `render.yaml` Blueprint to deploy both the FastAPI LangGraph backend (Web Service) and React frontend (Static Site).

---

## Project Structure

```
Fieldnote/
├── backend/                     # Python 3.12 + FastAPI + LangChain + LangGraph
│   ├── app/
│   │   ├── main.py              # REST API, SSE streaming, CORS, file uploads, rate limiting
│   │   ├── config.py            # Environment-driven Pydantic settings
│   │   ├── models.py            # Shared Pydantic schemas
│   │   ├── llm.py               # Multi-provider LangChain ChatModel factory
│   │   ├── graph.py             # LangGraph StateGraph multi-agent workflow
│   │   ├── store.py             # Persistent SQLite run archive (WAL mode)
│   │   └── tools/
│   │       ├── papers.py        # arXiv, OpenAlex, Crossref, Semantic Scholar + pypdf
│   │       ├── youtube.py       # Live YouTube search + transcript extraction
│   │       ├── docs.py          # Tavily / SearXNG / DuckDuckGo + Wikipedia + BS4
│   │       └── files.py         # Local/uploaded PDF, MD, TXT scanner
│   ├── tests/test_pipeline.py   # Pytest suite
│   ├── Dockerfile               # Production container
│   ├── requirements.txt
│   ├── runtime.txt
│   └── .env.example
├── frontend/                    # React 19 + TypeScript + Vite + affectUI (Clean)
│   ├── components.json          # shadcn config with @affectui registry
│   ├── src/
│   │   ├── components/
│   │   │   ├── ui/              # Free affectUI clean components
│   │   │   ├── AgentTrace.tsx   # Live LangGraph node & tool-call viewer
│   │   │   ├── BriefView.tsx    # Citation-linked brief, takeaways, follow-ups, export
│   │   │   ├── SourcesView.tsx  # Filterable papers/PDFs, YouTube transcripts, docs, BibTeX
│   │   │   └── SettingsDialog.tsx # Render backend URL & document upload manager
│   │   ├── api.ts               # REST + SSE client
│   │   ├── types.ts             # TypeScript API types
│   │   ├── index.css            # Neutral hairline design tokens
│   │   └── App.tsx              # Workbench shell
│   ├── package.json
│   └── vite.config.ts
├── render.yaml                  # Render Blueprint (backend + frontend)
├── .github/workflows/ci.yml     # CI for pytest + tsc + Vite build
└── LICENSE
```

---

## Local Development

### 1. Backend (FastAPI + LangGraph)

Requires Python 3.11+ (3.12 recommended).

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # optional: add OPENROUTER_API_KEY / OPENAI_API_KEY / etc.
uvicorn app.main:app --reload --port 8000
```

Interactive API docs are available at `http://localhost:8000/docs`.

### 2. Frontend (React 19 + Vite + affectUI)

Requires Node.js 20+.

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` directly to `http://127.0.0.1:8000`.

### Adding more affectUI components

`frontend/components.json` already registers the `@affectui` namespace:

```bash
cd frontend
npx shadcn@latest add @affectui/<component-name>
```

---

## Deploying to Render

### Option A: One-Click Blueprint (`render.yaml`)

1. Push this repository to GitHub.
2. In the [Render Dashboard](https://dashboard.render.com), click **New → Blueprint** and select `MahimVyas/Fieldnote`.
3. Render automatically provisions:
   - **`fieldnote-backend`** — Python 3.12 Web Service running `uvicorn app.main:app --host 0.0.0.0 --port $PORT` with health check `/api/health`.
   - **`fieldnote-frontend`** — Static Site built from `frontend/` with `VITE_API_BASE_URL` automatically wired to the backend URL.
4. (Recommended) Open **`fieldnote-backend` → Environment** and add at least one LLM key (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GOOGLE_API_KEY`).

### Option B: Docker

```bash
cd backend
docker build -t fieldnote-backend .
docker run --rm -p 8000:8000 -e OPENROUTER_API_KEY=your_key fieldnote-backend
```

---

## Environment Variables (`backend/`)

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8000` | Server port (set automatically by Render). |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Allowed frontend origins (comma-separated, or `*`). |
| `DATABASE_PATH` | `./data/fieldnote.db` | SQLite file for saved research runs. |
| `DOCUMENTS_PATH` | `./documents` | Directory for uploaded `.pdf`, `.md`, and `.txt` files. |
| `OPENROUTER_API_KEY` | — | Priority 1 LLM provider via LangChain (`OPENROUTER_MODEL` defaults to `openai/gpt-4o-mini`). |
| `OPENAI_API_KEY` | — | Priority 2 LLM provider (`OPENAI_MODEL` defaults to `gpt-4o-mini`). |
| `ANTHROPIC_API_KEY` | — | Priority 3 LLM provider (`ANTHROPIC_MODEL` defaults to `claude-3-5-sonnet-latest`). |
| `GOOGLE_API_KEY` | — | Priority 4 LLM provider (`GEMINI_MODEL` defaults to `gemini-2.0-flash`). |
| `OLLAMA_BASE_URL` | — | Priority 5 local LLM provider (`OLLAMA_MODEL` defaults to `llama3.2`). |
| `TAVILY_API_KEY` | — | Optional upgraded web & docs search. Falls back to DuckDuckGo + Wikipedia automatically. |
| `SEARXNG_URL` | — | Optional self-hosted SearXNG instance. |

---

## API Reference

| Method & Path | Description |
|---|---|
| `GET /api/health` | Service status, active LLM & search providers, run/document counts |
| `POST /api/runs` | Launch a LangGraph multi-agent research run (`202 Accepted`) |
| `GET /api/runs` | List saved research runs |
| `GET /api/runs/{id}` | Fetch full run state, sources, tool trace, and brief |
| `GET /api/runs/{id}/events` | Server-Sent Events stream of live agent & tool execution |
| `GET /api/runs/{id}/export?format=md\|json` | Download brief as Markdown or full run as JSON |
| `DELETE /api/runs/{id}` | Delete a saved run |
| `GET /api/youtube/{video_id}/transcript` | Fetch full timestamped YouTube transcript |
| `GET /api/documents` | List uploaded research files |
| `POST /api/documents/upload` | Upload `.pdf`, `.md`, or `.txt` file (up to 15 MB) |
| `GET /api/documents/{filename}` | Download/preview an uploaded file |
| `DELETE /api/documents/{filename}` | Delete an uploaded file |

---

## Verification

```bash
# Backend tests
cd backend && PYTHONPATH=. pytest -v

# Frontend type-check & production build
cd frontend && npm run typecheck && npm run build
```

## License

MIT — see [LICENSE](LICENSE).
