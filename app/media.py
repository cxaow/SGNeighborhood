"""Turn an uploaded photo or video into a list of JPEG frames for the vision model."""
import base64
from pathlib import Path

import cv2
import numpy as np

from . import config

VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp"}
MAX_SIDE = 1024  # downscale big images so requests stay small and fast


def is_video(path: Path, content_type: str | None = None) -> bool:
    if content_type and content_type.startswith("video/"):
        return True
    return path.suffix.lower() in VIDEO_EXT


def _encode(frame) -> bytes:
    h, w = frame.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError("Could not encode frame as JPEG")
    return buf.tobytes()


def image_frames(path: Path) -> list[bytes]:
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError("Could not read image file")
    return [_encode(img)]


def image_frames_from_bytes(image: bytes) -> list[bytes]:
    img = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read image file")
    return [_encode(img)]


def video_frames(path: Path) -> list[bytes]:
    """Grab ~1 frame every N seconds, capped at VIDEO_MAX_FRAMES, spread across the clip."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("Could not open video file")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    step = max(1, int(fps * config.VIDEO_FRAME_EVERY_SECONDS))
    idxs = list(range(0, total, step)) if total else [0]
    max_n = config.VIDEO_MAX_FRAMES
    if len(idxs) > max_n:  # long clip: spread evenly instead
        idxs = [int(i * (total - 1) / (max_n - 1)) for i in range(max_n)]
    frames = []
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, frame = cap.read()
        if ok:
            frames.append(_encode(frame))
    cap.release()
    if not frames:
        raise ValueError("No frames could be read from the video")
    return frames


def to_data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
