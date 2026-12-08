# CampusFlow

CampusFlow is a campus event discovery and announcement-review app. Its React frontend calls the existing Python extraction pipeline through FastAPI. Streamlit remains available as a fallback.

## Requirements

- Python 3.13
- Node.js 22.12+ and npm
- Tesseract OCR
- Ollama with `gemma3:4b` available locally

Install the Python dependencies and configure the local model:

```bash
python3.13 -m pip install -r requirements.txt
test -f .env || cp .env.example .env
ollama pull gemma3:4b
```

Keep Ollama running while extracting announcements. The default configuration uses `http://127.0.0.1:11434` and `gemma3:4b`.

## Run the development app

In the first terminal, from the project root:

```bash
python3.13 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open <http://127.0.0.1:5173>. Vite forwards `/api` requests to FastAPI on port 8000. By default, the app stores records in `data/campus_events.db` and uploaded posters in `data/posters/`. Set `CAMPUS_EVENTS_DB` and `CAMPUS_POSTER_DIR` before starting FastAPI to use alternate locations.

## Run the production frontend

Build the frontend, then start FastAPI:

```bash
cd frontend
npm ci
npm run build
cd ..
python3.13 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. FastAPI serves the built frontend and API.

## Streamlit fallback

The original Streamlit application remains available:

```bash
python3.13 -m streamlit run app.py
```

## Verification

```bash
python3.13 -m pytest -v
cd frontend
npm run build
npm test
```

Frontend browser screenshots and isolated live-integration logs are saved in `evaluation/evidence/campusflow-frontend-2026-12-06/`. The prior synthetic model evaluation evidence remains in its separate `evaluation/evidence/run-*/` directory.

## Submission files

Include the application sources and reproducibility files:

- `api/`, `pipeline/`, `storage/`, and `frontend/src/`
- `app.py` (Streamlit fallback)
- `requirements.txt` and `.env.example`
- `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, and `frontend/index.html`
- `tests/`
- `evaluation/` evidence files
- This `README.md`

Do not include `.env`, private database contents, virtual environments, `node_modules/`, or generated build output. Install and build from the included manifests when needed.
