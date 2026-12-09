"""Tiny SQLite store. One table, JSON columns for the AI result and status history."""
from contextlib import contextmanager
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config

SEV_ORDER = {"urgent": 0, "normal": 1, "low": 2}
STATUSES = ["submitted", "acknowledged", "in_progress", "resolved", "closed"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS reports (
            id TEXT PRIMARY KEY,
            created_at TEXT, updated_at TEXT,
            name TEXT, contact TEXT, anonymous INTEGER,
            block TEXT, unit TEXT, town_council TEXT,
            location TEXT NOT NULL DEFAULT '', shared_area TEXT NOT NULL DEFAULT '',
            picked_category TEXT, text TEXT,
            media_type TEXT, media_file TEXT, frame_files TEXT,
            ai TEXT, category TEXT, severity TEXT,
            status TEXT, assigned_to TEXT, staff_reply TEXT, history TEXT)""")
        report_columns = {row["name"] for row in c.execute("PRAGMA table_info(reports)")}
        if "location" not in report_columns:
            c.execute("ALTER TABLE reports ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        if "shared_area" not in report_columns:
            c.execute("ALTER TABLE reports ADD COLUMN shared_area TEXT NOT NULL DEFAULT ''")
        c.execute("""CREATE TABLE IF NOT EXISTS announcements (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            published_at TEXT)""")


def new_id() -> str:
    return "SGN-" + datetime.now().strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()


def _row(r) -> dict:
    d = dict(r)
    d["ai"] = json.loads(d["ai"] or "{}")
    d["frame_files"] = json.loads(d["frame_files"] or "[]")
    d["history"] = json.loads(d["history"] or "[]")
    d["anonymous"] = bool(d["anonymous"])
    return d


def create(rep: dict) -> dict:
    ts = rep.pop("created_at", None) or now()
    rep.update(created_at=ts, updated_at=ts, status="submitted",
               history=json.dumps([{"status": "submitted", "at": ts, "note": "Report received"}]),
               ai=json.dumps(rep["ai"]), frame_files=json.dumps(rep.get("frame_files", [])),
               category=rep["ai"]["category"], severity=rep["ai"]["severity"])
    cols = ",".join(rep)
    with conn() as c:
        c.execute(f"INSERT INTO reports ({cols}) VALUES ({','.join('?' * len(rep))})", list(rep.values()))
    return get(rep["id"])


def get(rid: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    return _row(r) if r else None


def list_all(status=None, severity=None, category=None, q=None) -> list[dict]:
    sql, args = "SELECT * FROM reports WHERE 1=1", []
    for col, val in (("status", status), ("severity", severity), ("category", category)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    if q:
        sql += " AND (text LIKE ? OR block LIKE ? OR id LIKE ?)"
        args += [f"%{q}%"] * 3
    with conn() as c:
        rows = [_row(r) for r in c.execute(sql, args)]
    open_first = lambda r: r["status"] in ("resolved", "closed")
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    rows.sort(key=lambda r: (open_first(r), SEV_ORDER.get(r["severity"], 9)))
    return rows


def update(rid: str, status=None, assigned_to=None, reply=None, shared_area=None) -> dict | None:
    rep = get(rid)
    if not rep:
        return None
    hist = rep["history"]
    ts = now()
    if status and status != rep["status"]:
        hist.append({"status": status, "at": ts, "note": reply or ""})
        rep["status"] = status
    elif reply:
        hist.append({"status": rep["status"], "at": ts, "note": reply})
    with conn() as c:
        c.execute("""UPDATE reports
                     SET status=?, assigned_to=?, staff_reply=?, history=?, updated_at=?, shared_area=?
                     WHERE id=?""",
                  (rep["status"], assigned_to if assigned_to is not None else rep["assigned_to"],
                   reply if reply else rep["staff_reply"], json.dumps(hist), ts,
                   shared_area if shared_area is not None else rep["shared_area"], rid))
    return get(rid)


def summary() -> dict:
    rows = list_all()
    today = datetime.now(timezone.utc).date().isoformat()
    return {
        "total": len(rows),
        "new_today": sum(r["created_at"].startswith(today) for r in rows),
        "open_urgent": sum(r["severity"] == "urgent" and r["status"] not in ("resolved", "closed") for r in rows),
        "pending": sum(r["status"] not in ("resolved", "closed") for r in rows),
        "resolved": sum(r["status"] in ("resolved", "closed") for r in rows),
    }


def patterns(days: int = 7, min_count: int = 3) -> list[dict]:
    """Cluster detection: several reports of the same kind in the same block in a short window."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with conn() as c:
        rows = c.execute("""SELECT block, category, COUNT(*) n, GROUP_CONCAT(id) ids, GROUP_CONCAT(unit) units
                            FROM reports WHERE created_at>=? AND block!='' GROUP BY block, category
                            HAVING n>=? ORDER BY n DESC""", (since, min_count)).fetchall()
    hints = {"water_leak": "likely a shared stack/common pipe problem; inspect the riser before individual flats",
             "electrical": "possible fault in a shared electrical riser or common circuit",
             "lift": "recurring lift fault; escalate to lift contractor for root-cause check",
             "cleanliness": "hotspot; consider extra cleaning rounds or a CCTV/enforcement check",
             "pest": "possible infestation source nearby; schedule block-wide pest control",
             "fire_hazard": "repeated fire-safety issues; consider a block inspection and resident notice"}
    return [{"block": r["block"], "category": r["category"], "count": r["n"],
             "report_ids": r["ids"].split(","), "units": [u for u in (r["units"] or "").split(",") if u],
             "insight": f"{r['n']} {r['category'].replace('_', ' ')} reports in Blk {r['block']} in the last {days} days: "
                        + hints.get(r["category"], "check for a common root cause")}
            for r in rows]


def _announcement(row) -> dict:
    return dict(row)


def list_announcements(published_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM announcements"
    if published_only:
        sql += " WHERE status='published'"
    sql += " ORDER BY COALESCE(published_at, created_at) DESC"
    with conn() as c:
        rows = c.execute(sql).fetchall()
    return [_announcement(row) for row in rows]


def create_announcement(title: str, body: str, status: str) -> dict:
    timestamp = now()
    announcement_id = secrets.token_hex(8)
    published_at = timestamp if status == "published" else None
    with conn() as c:
        c.execute(
            """INSERT INTO announcements
               (id, title, body, status, created_at, updated_at, published_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (announcement_id, title, body, status, timestamp, timestamp, published_at),
        )
    return get_announcement(announcement_id)


def get_announcement(announcement_id: str) -> dict | None:
    with conn() as c:
        row = c.execute(
            "SELECT * FROM announcements WHERE id=?", (announcement_id,)
        ).fetchone()
    return _announcement(row) if row else None


def update_announcement(announcement_id: str, title: str, body: str, status: str) -> dict | None:
    current = get_announcement(announcement_id)
    if not current:
        return None
    timestamp = now()
    published_at = current["published_at"]
    if status == "published" and not published_at:
        published_at = timestamp
    with conn() as c:
        c.execute(
            """UPDATE announcements
               SET title=?, body=?, status=?, updated_at=?, published_at=?
               WHERE id=?""",
            (title, body, status, timestamp, published_at, announcement_id),
        )
    return get_announcement(announcement_id)


def delete_announcement(announcement_id: str) -> bool:
    with conn() as c:
        cursor = c.execute("DELETE FROM announcements WHERE id=?", (announcement_id,))
    return cursor.rowcount > 0
