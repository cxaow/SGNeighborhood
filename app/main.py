import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, config, db, media

app = FastAPI(title="SGNeighbourhood API", version="0.1")
db.init()
STATIC = Path(__file__).parent / "static"
app.mount("/media", StaticFiles(directory=config.UPLOAD_DIR), name="media")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

MAX_UPLOAD_MB = 50


@app.get("/")
def home():
    return RedirectResponse("/static/resident.html")


@app.get("/api/health")
def health():
    return {"ok": True, "ai_mode": config.AI_MODE, "model": config.AI_MODEL, "base_url": config.AI_BASE_URL}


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
    result = ai.analyse(frames, text=text, picked=picked, is_video=is_vid, filename=file.filename or "")
    return {"media_type": "video" if is_vid else "photo", "media_file": dest.name,
            "frame_files": frame_files, "ai": result}


@app.post("/api/analyse")
async def analyse_only(file: UploadFile = File(...), text: str = Form(""), category: str = Form("")):
    """Run the AI on a photo/video without creating a report (handy for testing prompts)."""
    return save_and_analyse(file, text, category)


@app.post("/api/reports")
async def create_report(
    file: UploadFile = File(...),
    text: str = Form(""),
    category: str = Form(""),
    block: str = Form(""),
    unit: str = Form(""),
    town_council: str = Form(""),
    name: str = Form(""),
    contact: str = Form(""),
    anonymous: bool = Form(False),
):
    fields = save_and_analyse(file, text, category)
    rep = db.create({
        "id": db.new_id(), "name": "" if anonymous else name, "contact": "" if anonymous else contact,
        "anonymous": int(anonymous), "block": block.strip().upper().removeprefix("BLK").strip(),
        "unit": unit.strip(), "town_council": town_council, "picked_category": category, "text": text,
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


@app.patch("/api/reports/{rid}")
def update_report(rid: str, body: Update):
    if body.status and body.status not in db.STATUSES:
        raise HTTPException(400, f"status must be one of {db.STATUSES}")
    rep = db.update(rid, body.status, body.assigned_to, body.reply)
    if not rep:
        raise HTTPException(404, "Report not found")
    return rep


@app.get("/api/summary")
def summary():
    return db.summary()


@app.get("/api/patterns")
def patterns(days: int = 7, min_count: int = 3):
    return db.patterns(days, min_count)
