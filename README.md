# SGNeighbourhood

SGNeighbourhood is a local FastAPI demo for reporting neighbourhood issues with a photo or short video. Residents submit an issue through a simple portal; a Town Council dashboard shows priorities, media, AI findings, patterns, status updates, and assignments.

## RAG Chatbot Workflow

<img width="2586" height="1282" alt="image" src="https://github.com/user-attachments/assets/99803f49-e318-4822-9c6f-2c7e96e9b706" />

## Features

- Separate resident home, report submission, report list/detail, contact, and announcements pages
- Readable resident navigation with adjustable text size and a Town Council information chatbot entry point
- Required report category and location description, with optional block and unit/zone details
- Published Town Council announcements, managed from the council workspace
- Resident reporting for categories such as water leaks, fire hazards, lifts, cleanliness, repairs, pests, and electrical issues
- Photo and video uploads
- Live AI draft descriptions from photos or sampled video frames; residents can review and choose whether to use the suggestion
- Voice recording with automatic language detection and English translation
- Photo and video frame analysis
- Mock AI mode that works without a model or API key
- Optional live AI analysis through an OpenAI-compatible API
- SQLite report storage with status history and staff replies
- Block-level pattern detection for repeated report types
- Council dashboard with live refresh, filtering, search, responsibility assessment, and assignment
- Residents provide issue details; Town Council staff assess responsibility and assign the case

The resident chatbot uses an n8n Chat Trigger webhook when configured. Set `N8N_CHAT_WEBHOOK_URL` in the server environment to the active n8n Production webhook. Chat is unavailable when this value is unset. The webhook workflow is responsible for connecting to its Town Council knowledge sources.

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

- Sign in: <http://127.0.0.1:8000>
- Resident home: <http://127.0.0.1:8000/static/resident-home.html>
- Council dashboard: <http://127.0.0.1:8000/static/dashboard.html>
- Make a report: <http://127.0.0.1:8000/static/resident.html>
- My reports: <http://127.0.0.1:8000/static/my-reports.html>
- Announcements: <http://127.0.0.1:8000/static/announcements.html>
- Contact us: <http://127.0.0.1:8000/static/contact.html>
- Manage announcements: <http://127.0.0.1:8000/static/council-announcements.html>
- Swagger API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/health>

Mock AI mode is the default. No model or API key is required for the demo.

## Optional live AI mode

Create a `.env` file in the project root. For example:

```dotenv
AI_MODE=live
AI_BASE_URL=https://api.groq.com/openai/v1
GROQ_API_KEY=your-api-key
AI_MODEL=your-vision-model
AI_AUDIO_TRANSLATION_MODEL=whisper-large-v3
AI_FALLBACK_TO_MOCK=true
AI_TIMEOUT_SECONDS=90
VIDEO_MAX_FRAMES=6
VIDEO_FRAME_EVERY_SECONDS=2
```

The app uses an OpenAI-compatible chat completions endpoint. Set `AI_FALLBACK_TO_MOCK=false` if live failures should be returned as errors instead of falling back to mock analysis.

Keep API keys in `.env` and do not commit them.

When live AI is enabled, selecting a photo or video sends the photo or sampled video frames, selected category, and any description already entered to the configured AI endpoint to create a draft. Video samples are held in a temporary file only while frames are extracted; the draft endpoint does not retain the upload. Voice recordings are sent to the configured OpenAI-compatible audio-translations endpoint, which detects the spoken language and returns English. The provider must support this endpoint and the configured `AI_AUDIO_TRANSLATION_MODEL`. Residents can review and edit suggestions before submitting.

This prototype uses demo resident access. Report lookup and council report-management APIs are not protected by resident authentication, so do not deploy it publicly with real personal information. The council token only protects announcement management when `APP_ENV=production` is set; it does not secure report data.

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
| `POST` | `/api/describe` | Generate a photo or video-frame description without retaining the upload |
| `POST` | `/api/transcribe` | Detect spoken language and translate an audio recording into English |
| `POST` | `/api/reports` | Create a report |
| `GET` | `/api/reports` | List and filter reports |
| `GET` | `/api/reports/{id}` | Get one report and its status history |
| `PATCH` | `/api/reports/{id}` | Update status, responsibility assessment, assignment, or staff reply |
| `GET` | `/api/summary` | Get dashboard summary counts |
| `GET` | `/api/patterns` | Get repeated report patterns |
| `GET` | `/api/announcements` | List published announcements |
| `POST` | `/api/chat` | Send a resident question to the configured n8n workflow |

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
