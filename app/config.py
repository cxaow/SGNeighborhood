import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

AI_MODE = os.getenv("AI_MODE", "mock").lower()  # "mock" or "live"
AI_BASE_URL = os.getenv("AI_BASE_URL", "http://localhost:11434/v1")
AI_API_KEY = os.getenv("AI_API_KEY", "ollama")
AI_MODEL = os.getenv("AI_MODEL", "qwen2.5vl:7b")
AI_FALLBACK_TO_MOCK = os.getenv("AI_FALLBACK_TO_MOCK", "true").lower() == "true"
AI_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "90"))

VIDEO_MAX_FRAMES = int(os.getenv("VIDEO_MAX_FRAMES", "6"))
VIDEO_FRAME_EVERY_SECONDS = float(os.getenv("VIDEO_FRAME_EVERY_SECONDS", "2"))

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "sgneighbourhood.db"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
