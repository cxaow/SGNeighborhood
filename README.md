# SGNeighbourhood

SGNeighbourhood is a local FastAPI demo for reporting neighbourhood issues with a photo or short video. Residents submit an issue through a simple portal; a Town Council dashboard shows priorities, media, AI findings, patterns, status updates, and assignments.

## Features

- Resident reporting for categories such as water leaks, fire hazards, lifts, cleanliness, repairs, pests, and electrical issues
- Photo and video uploads
- Photo and video frame analysis
- Mock AI mode that works without a model or API key
- Optional live AI analysis through an OpenAI-compatible API
- SQLite report storage with status history and staff replies
- Block-level pattern detection for repeated report types
- Council dashboard with live refresh, filtering, and search

## Requirements

- Python 3.10 or newer
- Windows, macOS, or Linux
- For live AI mode: an OpenAI-compatible API endpoint and API key

## Quick start

Create a virtual environment and install the required packages:

**Windows (PowerShell)**

```powershell
cd C:\path\to\HackRift\SG-Neighbourhood
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install fastapi uvicorn python-dotenv python-multipart openai opencv-python
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**macOS or Linux**

```bash
cd /path/to/HackRift/SG-Neighbourhood
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install fastapi uvicorn python-dotenv python-multipart openai opencv-python
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Keep the terminal open while using the app. Press **Ctrl+C** to stop it.

## Open the app

- Resident portal: <http://127.0.0.1:8000>
- Council dashboard: <http://127.0.0.1:8000/static/dashboard.html>
- Swagger API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/health>

Mock AI mode is the default. No model or API key is required for the demo.

## Optional live AI mode

Create a `.env` file in the project root. For example:

```dotenv
AI_MODE=live
AI_BASE_URL=https://api.example.com/v1
AI_API_KEY=your-api-key
AI_MODEL=your-vision-model
AI_FALLBACK_TO_MOCK=true
AI_TIMEOUT_SECONDS=90
VIDEO_MAX_FRAMES=6
VIDEO_FRAME_EVERY_SECONDS=2
```

The app uses an OpenAI-compatible chat completions endpoint. Set `AI_FALLBACK_TO_MOCK=false` if live failures should be returned as errors instead of falling back to mock analysis.

Keep API keys in `.env` and do not commit them.

## Data and uploads

- SQLite database: `data/sgneighbourhood.db`
- Uploaded media and extracted frames: `data/uploads/`
- Data paths can be changed with `DATA_DIR` in `.env`

The database and uploads are created automatically on the first run.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Check server and AI configuration |
| `POST` | `/api/analyse` | Analyse a photo or video without saving a report |
| `POST` | `/api/reports` | Create a report |
| `GET` | `/api/reports` | List and filter reports |
| `GET` | `/api/reports/{id}` | Get one report and its status history |
| `PATCH` | `/api/reports/{id}` | Update status, assignment, or staff reply |
| `GET` | `/api/summary` | Get dashboard summary counts |
| `GET` | `/api/patterns` | Get repeated report patterns |

## Project layout

```text
app/main.py          FastAPI routes and upload handling
app/ai.py            Mock and live vision analysis
app/config.py        Environment configuration
app/db.py            SQLite storage and report queries
app/media.py         Image/video frame extraction
app/static/          Resident portal and council dashboard
data/                Local database and uploaded media
```
