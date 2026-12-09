import json
import shutil
import tempfile
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from openai import APIError, AuthenticationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, config, db, media

app = FastAPI(title="SGNeighbourhood API", version="0.1")
db.init()
STATIC = Path(__file__).parent / "static"
app.mount("/media", StaticFiles(directory=config.UPLOAD_DIR), name="media")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

MAX_UPLOAD_MB = 50
MAX_AUDIO_UPLOAD_MB = 25
REPORT_CATEGORIES = {"fire", "leak", "light", "lift", "cleanliness", "repair", "other", "emergency"}


@app.get("/")
def home():
    return RedirectResponse("/static/login.html")


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "ai_mode": config.AI_MODE,
        "model": config.AI_MODEL,
        "base_url": config.AI_BASE_URL,
        "chat_configured": bool(config.N8N_CHAT_WEBHOOK_URL),
        "council_auth_required": config.APP_ENV == "production",
    }


def _require_council_access(x_council_token: str | None = Header(default=None)):
    if config.APP_ENV != "production":
        return
    if not config.COUNCIL_ADMIN_TOKEN:
        raise HTTPException(503, "Council access is not configured on this server.")
    if x_council_token != config.COUNCIL_ADMIN_TOKEN:
        raise HTTPException(401, "Council access token is missing or invalid.")


def _ai_provider_error(error: APIError, feature: str) -> HTTPException:
    if isinstance(error, AuthenticationError):
        detail = "The AI provider rejected its API key. Update AI_API_KEY or GROQ_API_KEY in .env with a valid key."
    else:
        detail = f"The AI provider could not {feature}. Check AI_BASE_URL and the configured model."
    return HTTPException(502, detail)


def save_and_analyse(file: UploadFile, text: str, picked: str) -> dict:
    """Save the upload, extract frames, run AI. Returns fields for the report row."""
    suffix = Path(file.filename or "upload.jpg").suffix.lower() or ".jpg"
    key = uuid.uuid4().hex[:12]
    dest = config.UPLOAD_DIR / f"{key}{suffix}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    if dest.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024:
        dest.unlink()
        raise HTTPException(413, f"File too large (max {MAX_UPLOAD_MB} MB)")
    is_vid = media.is_video(dest, file.content_type)
    try:
        frames = media.video_frames(dest) if is_vid else media.image_frames(dest)
    except ValueError as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, str(e))
    # Keep the exact frames the model saw, for the "What AI sees" panel.
    frame_files = []
    for i, fr in enumerate(frames):
        name = f"{key}_f{i}.jpg"
        (config.UPLOAD_DIR / name).write_bytes(fr)
        frame_files.append(name)
    try:
        result = ai.analyse(frames, text=text, picked=picked, is_video=is_vid, filename=file.filename or "")
    except APIError as e:
        dest.unlink(missing_ok=True)
        for name in frame_files:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)
        raise _ai_provider_error(e, "analyse this media") from e
    return {"media_type": "video" if is_vid else "photo", "media_file": dest.name,
            "frame_files": frame_files, "ai": result}


@app.post("/api/analyse")
async def analyse_only(file: UploadFile = File(...), text: str = Form(""), category: str = Form("")):
    """Run the AI on a photo/video without creating a report (handy for testing prompts)."""
    return save_and_analyse(file, text, category)


@app.post("/api/describe")
async def describe_media(
    file: UploadFile = File(...),
    text: str = Form(""),
    category: str = Form(""),
):
    """Describe an uploaded photo or sampled video frames without storing the media."""
    filename = file.filename or ""
    is_video = media.is_video(Path(filename), file.content_type)
    if file.content_type and not file.content_type.startswith("image/") and not is_video:
        raise HTTPException(415, "Choose a photo or video to generate an AI description.")
    uploaded_media = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(uploaded_media) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File too large (max {MAX_UPLOAD_MB} MB)")
    try:
        if is_video:
            suffix = Path(filename).suffix.lower()
            if suffix not in media.VIDEO_EXT:
                suffix = ".mp4"
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                    temp_path = Path(temp_file.name)
                    temp_file.write(uploaded_media)
                frames = media.video_frames(temp_path)
            finally:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
        else:
            frames = media.image_frames_from_bytes(uploaded_media)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        result = ai.analyse(
            frames,
            text=text,
            picked=category,
            is_video=is_video,
            filename=filename,
        )
    except APIError as e:
        raise _ai_provider_error(e, "describe this media") from e
    return {"ai": result}


@app.post("/api/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("audio/"):
        raise HTTPException(415, "Record a voice note to transcribe it.")
    audio = await file.read(MAX_AUDIO_UPLOAD_MB * 1024 * 1024 + 1)
    if len(audio) > MAX_AUDIO_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"Audio file too large (max {MAX_AUDIO_UPLOAD_MB} MB)")
    try:
        transcript = ai.translate_audio_to_english(
            audio,
            file.filename or "voice-note.webm",
            file.content_type,
        )
    except APIError as e:
        raise _ai_provider_error(
            e,
            "transcribe and translate this audio. Confirm the provider supports audio translations "
            "and AI_AUDIO_TRANSLATION_MODEL is available",
        ) from e
    if not transcript:
        raise HTTPException(422, "No speech was detected. Try recording again or type your description.")
    return {"text": transcript}


@app.post("/api/reports")
async def create_report(
    file: UploadFile = File(...),
    text: str = Form(""),
    category: str = Form(""),
    block: str = Form(""),
    unit: str = Form(""),
    location: str = Form(""),
    town_council: str = Form(""),
    name: str = Form(""),
    contact: str = Form(""),
    anonymous: bool = Form(False),
):
    if category not in REPORT_CATEGORIES:
        raise HTTPException(422, "Choose a report category.")
    if not location.strip():
        raise HTTPException(422, "Describe where the issue is located.")
    fields = save_and_analyse(file, text, category)
    rep = db.create({
        "id": db.new_id(), "name": "" if anonymous else name, "contact": "" if anonymous else contact,
        "anonymous": int(anonymous), "block": block.strip().upper().removeprefix("BLK").strip(),
        "unit": unit.strip(), "location": location.strip(), "shared_area": "",
        "town_council": town_council, "picked_category": category, "text": text,
        **fields,
    })
    return rep


@app.get("/api/reports")
def list_reports(status: str | None = None, severity: str | None = None,
                 category: str | None = None, q: str | None = None):
    return db.list_all(status, severity, category, q)


@app.get("/api/reports/{rid}")
def get_report(rid: str):
    rep = db.get(rid)
    if not rep:
        raise HTTPException(404, "Report not found")
    return rep


class Update(BaseModel):
    status: str | None = None
    assigned_to: str | None = None
    reply: str | None = None
    shared_area: str | None = None


@app.patch("/api/reports/{rid}")
def update_report(rid: str, body: Update):
    if body.status and body.status not in db.STATUSES:
        raise HTTPException(400, f"status must be one of {db.STATUSES}")
    if body.shared_area is not None and body.shared_area not in {"", "common_area", "private_residence", "other_agency"}:
        raise HTTPException(400, "shared_area must be a supported Council assessment.")
    rep = db.update(
        rid,
        status=body.status,
        assigned_to=body.assigned_to,
        reply=body.reply,
        shared_area=body.shared_area,
    )
    if not rep:
        raise HTTPException(404, "Report not found")
    return rep


@app.get("/api/summary")
def summary():
    return db.summary()


@app.get("/api/patterns")
def patterns(days: int = 7, min_count: int = 3):
    return db.patterns(days, min_count)


class AnnouncementInput(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=5000)
    status: str = "draft"


def _validate_announcement(payload: AnnouncementInput):
    if payload.status not in {"draft", "published", "archived"}:
        raise HTTPException(400, "status must be draft, published, or archived")
    title, body = payload.title.strip(), payload.body.strip()
    if not title or not body:
        raise HTTPException(400, "title and body must not be blank")
    return title, body


@app.get("/api/announcements")
def public_announcements():
    return db.list_announcements(published_only=True)


@app.get("/api/announcements/manage", dependencies=[Depends(_require_council_access)])
def manage_announcements():
    return db.list_announcements()


@app.post("/api/announcements", dependencies=[Depends(_require_council_access)])
def create_announcement(payload: AnnouncementInput):
    title, body = _validate_announcement(payload)
    return db.create_announcement(title, body, payload.status)


@app.patch("/api/announcements/{announcement_id}", dependencies=[Depends(_require_council_access)])
def update_announcement(announcement_id: str, payload: AnnouncementInput):
    title, body = _validate_announcement(payload)
    result = db.update_announcement(announcement_id, title, body, payload.status)
    if not result:
        raise HTTPException(404, "Announcement not found")
    return result


@app.delete("/api/announcements/{announcement_id}", dependencies=[Depends(_require_council_access)])
def delete_announcement(announcement_id: str):
    if not db.delete_announcement(announcement_id):
        raise HTTPException(404, "Announcement not found")
    return {"ok": True}


class ChatInput(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(default="resident", max_length=120)


@app.post("/api/chat")
def chat(payload: ChatInput):
    question = payload.question.strip()
    if not question:
        raise HTTPException(400, "Enter a question.")
    if not config.N8N_CHAT_WEBHOOK_URL:
        raise HTTPException(503, "The resident chat service is not configured.")
    request = Request(
        config.N8N_CHAT_WEBHOOK_URL,
        data=json.dumps({"chatInput": question, "sessionId": payload.session_id}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=config.AI_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError) as error:
        raise HTTPException(502, "The resident chat service could not be reached.") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(502, "The resident chat service returned an invalid response.") from error
    if isinstance(result, list) and result:
        result = result[0]
    answer = result.get("output") or result.get("text") or result.get("response") if isinstance(result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(502, "The resident chat service returned no answer.")
    return {"answer": answer.strip()}
