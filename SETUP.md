# AXIS Talent Intelligence — Setup Guide

Complete step-by-step instructions to install all dependencies and run the full AXIS stack locally.

---

## Prerequisites

| Tool | Minimum Version | Download |
|------|----------------|---------|
| **Python** | 3.11+ | https://www.python.org/downloads/ |
| **Node.js** | 18.17+ (LTS) | https://nodejs.org/en/download |
| **npm** | 9+ (bundled with Node.js) | — |
| **Git** | any | https://git-scm.com/ |

> **Windows note**: After installing Node.js, open a new PowerShell window so the `node` and `npm` commands are on your `PATH`.

---

## 1 — Clone the repository

```powershell
git clone <your-repo-url>
cd AXS-TALENT-AYALA
```

---

## 2 — Python backend setup

### 2a. Create a virtual environment (recommended)

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### 2b. Install Python dependencies

```powershell
pip install -r src\axis_talent_intelligence\requirements.txt
```

**Key packages installed:**

| Package | Purpose |
|---------|---------|
| `fastapi` + `uvicorn[standard]` | HTTP API server |
| `sqlalchemy` + `aiosqlite` | Async SQLite ORM |
| `pydantic` | Request/response validation |
| `python-dotenv` | Loads `.env` config |
| `python-multipart` | File upload handling (CV ingestion) |
| `pdfplumber` | PDF text extraction |
| `numpy` | Numeric operations / embeddings |
| `sentence-transformers` | Semantic skill matching (optional — heavy, ~1 GB) |
| `beautifulsoup4` | HTML parsing for job data |
| `openai` | LLM calls via OpenAI or OpenRouter |
| `requests` | Gemini REST API direct calls |
| `crewai` | Multi-agent orchestration (optional) |

> **Skipping heavy deps**: If you don't need AI embeddings, comment out `sentence-transformers` and `crewai` in `requirements.txt` before installing. The app falls back to its built-in deterministic engine automatically.

---

## 3 — Environment / API keys (.env)

Create a `.env` file at the **project root** (`AXS-TALENT-AYALA/.env`):

```dotenv
# ─── LLM Provider (pick ONE or more — all optional) ───────────────────────────
# Google Gemini (recommended — gemini-1.5-flash, direct REST)
GEMINI_API_KEY=your_gemini_api_key_here

# OpenRouter relay (access hundreds of models; sign up at openrouter.ai)
# OPENROUTER_API_KEY=sk-or-...
# OPENROUTER_MODEL=openai/gpt-4o-mini

# OpenAI direct
# OPENAI_API_KEY=sk-...

# Groq (llama3-8b-8192)
# GROQ_API_KEY=gsk_...
```

> If **no** API key is set, AXIS runs fully offline using its built-in deterministic scoring engine — no AI calls are made and no key is required.

---

## 4 — Frontend (Next.js) setup

```powershell
cd frontend
npm install
```

**Key npm packages installed:**

| Package | Purpose |
|---------|---------|
| `next@16.2.6` | React full-stack framework (SSG export) |
| `react@^19` + `react-dom@^19` | UI runtime |
| `lucide-react@^1.16.0` | Icon library |
| `tailwindcss@^4.3.3` | Utility CSS framework |
| `clsx` + `tailwind-merge` | Conditional class utilities |
| `class-variance-authority` | Component variant styling |
| `@base-ui/react` | Headless accessible UI primitives |
| `tw-animate-css` | CSS animation utilities |
| `@vercel/analytics` | Analytics (no-op locally) |
| `typescript@5.7.3` | Type safety |
| `postcss` + `@tailwindcss/postcss` | CSS build tooling |

---

## 5 — Build the frontend

The Python server serves the **pre-built static frontend** from `frontend/out/`. You must build it at least once (and after every frontend code change):

```powershell
# From the frontend/ directory
npm run build
```

This generates the `frontend/out/` static export that the FastAPI server mounts.

---

## 6 — Run the application

From the **project root**:

```powershell
python src/axis_talent_intelligence/app.py
```

Then open **http://127.0.0.1:8000** in your browser.

> The first run seeds the database and runs AI diagnostics in the background. The dashboard shows a progress screen while it processes — this takes ~30–60 seconds depending on your hardware.

---

## 7 — Development workflow (hot-reload)

For active frontend development, run the Next.js dev server separately:

```powershell
# Terminal 1 — Python backend
python src/axis_talent_intelligence/app.py

# Terminal 2 — Next.js dev server (hot-reload)
cd frontend
npm run dev
```

Then open **http://localhost:3000** — the dev server proxies `/api/` calls to FastAPI on port 8000.

> After finishing development, always run `npm run build` to update `frontend/out/` so the Python server picks up your changes.

---

## 8 — Reset the simulation

To restore all candidates to their original seed state (useful for demos):

- Click the **Reset Sim** button (🔄) in the top navigation bar, OR
- Call the API directly:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ld/reset" -Method POST
```

---

## 9 — Troubleshooting

| Problem | Fix |
|---------|-----|
| `npm: command not found` | Install Node.js from nodejs.org and reopen your terminal |
| `python: command not found` | Install Python 3.11+ and add it to PATH |
| `ModuleNotFoundError: aiosqlite` | Run `pip install -r src\axis_talent_intelligence\requirements.txt` inside your venv |
| Frontend shows blank page | Run `npm run build` inside `frontend/` then restart the Python server |
| Reassessment API error | Ensure the Python server is running on port 8000 |
| `GEMINI_API_KEY not working` | Verify the key in `.env` is valid and the file is at the project root |
