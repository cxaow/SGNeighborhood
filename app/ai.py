"""AI analysis: Qwen2.5-VL via any OpenAI-compatible endpoint, plus a mock mode for demos."""
import json
import re
import time

from . import config
from .media import to_data_url

CATEGORIES = ["water_leak", "fire_hazard", "electrical", "lift", "cleanliness", "repair", "pest", "other"]
SEVERITIES = ["urgent", "normal", "low"]

PROMPT = """You are an experienced Singapore HDB Town Council estate inspector.
You are shown {n} image(s){video_note}. The resident wrote: "{text}" (category they picked: {picked}).

Analyse what you can SEE. Do not invent details that are not visible.
Return ONLY a JSON object, no markdown, with exactly these keys:
{{"category": one of {cats},
 "severity": "urgent" (danger to life or property now: fire, smoke, sparks, exposed wires, blocked exits, gas, gushing water, trapped in lift) | "normal" (needs repair, no immediate danger) | "low" (cosmetic, enquiry),
 "confidence": number 0-1,
 "description": "one plain-English sentence describing what is visible",
 "hazards": ["short hazard labels, empty list if none"],
 "suggested_action": "what Town Council staff should do next",
 "resident_tip": "one or two simple, safe steps the resident can take right now (for seniors)",
 "responsibility": "town_council" (common property: corridors, lifts, void decks, common pipes) | "resident" (inside the flat) | "unclear"}}"""


def _build_messages(frames: list[bytes], text: str, picked: str, is_video: bool):
    prompt = PROMPT.format(
        n=len(frames),
        video_note=" taken as frames from one short video in time order; summarise the issue across all frames" if is_video else "",
        text=(text or "(no description)").replace('"', "'"),
        picked=picked or "none",
        cats="|".join(CATEGORIES),
    )
    content = [{"type": "text", "text": prompt}]
    content += [{"type": "image_url", "image_url": {"url": to_data_url(f)}} for f in frames]
    return [{"role": "user", "content": content}]


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)  # model wrapped JSON in prose
        if not m:
            raise
        return json.loads(m.group(0))


def normalise(d: dict) -> dict:
    """Make sure the dashboard always gets the same shape, whatever the model returns."""
    cat = str(d.get("category", "other")).lower().strip()
    sev = str(d.get("severity", "normal")).lower().strip()
    hazards = d.get("hazards") or []
    if isinstance(hazards, str):
        hazards = [hazards]
    try:
        conf = max(0.0, min(1.0, float(d.get("confidence", 0.7))))
    except (TypeError, ValueError):
        conf = 0.7
    resp = str(d.get("responsibility", "unclear")).lower()
    return {
        "category": cat if cat in CATEGORIES else "other",
        "severity": sev if sev in SEVERITIES else "normal",
        "confidence": round(conf, 2),
        "description": str(d.get("description", "")).strip(),
        "hazards": [str(h) for h in hazards][:8],
        "suggested_action": str(d.get("suggested_action", "")).strip(),
        "resident_tip": str(d.get("resident_tip", "")).strip(),
        "responsibility": resp if resp in ("town_council", "resident", "unclear") else "unclear",
    }


def analyse_live(frames, text, picked, is_video) -> dict:
    from openai import OpenAI

    client = OpenAI(base_url=config.AI_BASE_URL, api_key=config.AI_API_KEY, timeout=config.AI_TIMEOUT_SECONDS)
    res = client.chat.completions.create(
        model=config.AI_MODEL,
        messages=_build_messages(frames, text, picked, is_video),
        temperature=0.1,
    )
    return normalise(_parse_json(res.choices[0].message.content or ""))


def translate_audio_to_english(audio: bytes, filename: str, content_type: str) -> str:
    """Detect the spoken language and return an English translation."""
    from openai import OpenAI

    client = OpenAI(base_url=config.AI_BASE_URL, api_key=config.AI_API_KEY, timeout=config.AI_TIMEOUT_SECONDS)
    result = client.audio.translations.create(
        model=config.AI_AUDIO_TRANSLATION_MODEL,
        file=(filename, audio, content_type),
        response_format="json",
    )
    translated = result if isinstance(result, str) else result.text
    return translated.strip()


# ---------------- Mock mode: keyword rules (no model needed) ----------------
MOCK_RULES = [
    # (keywords, category, severity, hazards, action, tip, responsibility)
    (["fire", "smoke", "burning", "flame", "spark"], "fire_hazard", "urgent",
     ["Fire / smoke"], "Dispatch duty officer immediately and alert SCDF if fire is active.",
     "If there is fire or thick smoke, leave the area and call 995. Do not use the lift.", "town_council"),
    (["gas"], "fire_hazard", "urgent", ["Possible gas leak"],
     "Alert duty officer and gas provider; cordon off the area.",
     "Do not switch any lights or appliances on or off. Open windows, leave, and call 995.", "unclear"),
    (["exposed wire", "wire", "electric", "socket", "short circuit", "trip"], "electrical", "urgent",
     ["Electrical risk"], "Send licensed electrician; isolate the circuit.",
     "Stay away and do not touch. If it's in your flat, switch off the main breaker at the DB box.", "unclear"),
    (["blocked exit", "obstruct", "staircase blocked", "clutter", "bulky"], "fire_hazard", "urgent",
     ["Blocked escape route"], "Inspect and issue removal notice; clear the escape route.",
     "Do not move heavy items yourself. Keep the area clear and wait for staff.", "town_council"),
    (["gushing", "burst", "flood", "pipe"], "water_leak", "urgent",
     ["Water damage", "Slip hazard"], "Send plumber; check for a common pipe fault in this block.",
     "Turn off the water valve (usually near the kitchen sink or water meter). Move valuables and switch off power sockets near water.", "unclear"),
    (["leak", "drip", "water", "ceiling", "seep"], "water_leak", "normal",
     ["Water damage", "Slip hazard"], "Schedule plumber inspection within 24 hours.",
     "Place a pail under the drip and wipe the floor to prevent falls.", "unclear"),
    (["lift", "elevator", "stuck", "trapped"], "lift", "normal",
     ["Lift out of service"], "Notify lift contractor; check lift fault log.",
     "If someone is trapped, press the lift alarm button and stay calm. Use another lift meanwhile.", "town_council"),
    (["light", "lamp", "dark", "bulb"], "repair", "normal",
     ["Poor lighting at night"], "Schedule lighting replacement.",
     "Use another lit route at night and carry a torch if possible.", "town_council"),
    (["rubbish", "dirty", "litter", "smell", "trash", "dirt", "stain"], "cleanliness", "low",
     [], "Add to the next cleaning round.", "Avoid the area if it is slippery.", "town_council"),
    (["cockroach", "rat", "mosquito", "pest", "bee"], "pest", "normal",
     ["Pest / health risk"], "Arrange pest control visit.", "Keep food covered and drains clean.", "town_council"),
    (["crack", "broken", "damaged", "railing", "fence", "tile"], "repair", "normal",
     ["Trip or injury risk"], "Schedule repair inspection.", "Keep children and seniors away from the damaged area.", "town_council"),
]

PICKED_MAP = {"emergency": "fire_hazard", "fire": "fire_hazard", "light": "repair", "lift": "lift",
              "cleanliness": "cleanliness", "repair": "repair", "leak": "water_leak", "enquiry": "other"}


def analyse_mock(frames, text, picked, is_video, filename="") -> dict:
    blob = f"{text} {picked} {filename}".lower()
    for kws, cat, sev, hz, action, tip, resp in MOCK_RULES:
        hit = next((k for k in kws if k in blob), None)
        if hit:
            return normalise({
                "category": cat, "severity": sev, "confidence": 0.82, "hazards": hz,
                "description": f"[Mock AI] {'Video' if is_video else 'Photo'} report matched '{hit}' "
                               f"across {len(frames)} frame(s).",
                "suggested_action": action, "resident_tip": tip, "responsibility": resp,
            })
    cat = PICKED_MAP.get((picked or "").lower(), "other")
    return normalise({
        "category": cat, "severity": "low", "confidence": 0.4, "hazards": [],
        "description": f"[Mock AI] No clear hazard keywords found in {len(frames)} frame(s).",
        "suggested_action": "Review manually.", "resident_tip": "Staff will review your report.",
    })


def analyse(frames: list[bytes], text: str = "", picked: str = "", is_video: bool = False, filename: str = "") -> dict:
    """Returns the normalised analysis plus meta about which engine produced it."""
    t0 = time.time()
    if config.AI_MODE == "live":
        try:
            out = analyse_live(frames, text, picked, is_video)
            out["engine"] = config.AI_MODEL
        except Exception as e:  # network, model not pulled, bad JSON...
            if not config.AI_FALLBACK_TO_MOCK:
                raise
            out = analyse_mock(frames, text, picked, is_video, filename)
            out["engine"] = f"mock (fallback: {type(e).__name__}: {str(e)[:120]})"
    else:
        out = analyse_mock(frames, text, picked, is_video, filename)
        out["engine"] = "mock"
    out["frames_analysed"] = len(frames)
    out["latency_ms"] = int((time.time() - t0) * 1000)
    return out
