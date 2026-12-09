import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import httpx
import numpy as np
from fastapi import HTTPException, UploadFile
from openai import AuthenticationError
from starlette.datastructures import Headers

from app import ai, db
from app.main import Update, _require_council_access, create_report, describe_media, home, transcribe_audio, update_report


class ResidentPageStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test.db"
        self.database_patch = patch.object(db.config, "DB_PATH", self.database_path)
        self.database_patch.start()
        db.init()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_dir.cleanup()

    def test_public_feed_only_includes_published_announcements(self):
        draft = db.create_announcement("Draft notice", "Not public yet.", "draft")
        published = db.create_announcement("Published notice", "Visible to residents.", "published")

        self.assertEqual([published["id"]], [item["id"] for item in db.list_announcements(published_only=True)])
        self.assertEqual({"draft", "published"}, {item["status"] for item in db.list_announcements()})
        self.assertNotEqual(draft["id"], published["id"])

    def test_announcement_can_be_published_updated_and_deleted(self):
        item = db.create_announcement("Initial title", "Initial body", "draft")
        updated = db.update_announcement(item["id"], "Updated title", "Updated body", "published")

        self.assertEqual("Updated title", updated["title"])
        self.assertIsNotNone(updated["published_at"])
        self.assertEqual("Updated body", db.list_announcements(published_only=True)[0]["body"])
        self.assertTrue(db.delete_announcement(item["id"]))
        self.assertFalse(db.delete_announcement(item["id"]))

    def test_report_location_and_status_updates_are_persisted(self):
        report = db.create({
            "id": db.new_id(),
            "name": "",
            "contact": "",
            "anonymous": 1,
            "block": "",
            "unit": "",
            "location": "Lift lobby",
            "shared_area": "yes",
            "town_council": "",
            "picked_category": "leak",
            "text": "Water is dripping.",
            "media_type": "photo",
            "media_file": "sample.jpg",
            "frame_files": [],
            "ai": {"category": "water_leak", "severity": "normal"},
        })

        updated = db.update(
            report["id"],
            status="in_progress",
            reply="A plumber has been assigned.",
            shared_area="common_area",
        )
        fetched = db.get(report["id"])

        self.assertEqual("Lift lobby", fetched["location"])
        self.assertEqual("common_area", fetched["shared_area"])
        self.assertEqual("in_progress", updated["status"])
        self.assertEqual("in_progress", fetched["status"])
        self.assertEqual("A plumber has been assigned.", fetched["staff_reply"])

    def test_council_can_assess_responsibility_and_assign_a_report(self):
        report = db.create({
            "id": db.new_id(),
            "name": "",
            "contact": "",
            "anonymous": 1,
            "block": "",
            "unit": "",
            "location": "Lift lobby",
            "shared_area": "",
            "town_council": "",
            "picked_category": "repair",
            "text": "Loose tile.",
            "media_type": "photo",
            "media_file": "sample.jpg",
            "frame_files": [],
            "ai": {"category": "repair", "severity": "normal"},
        })

        updated = update_report(
            report["id"],
            Update(shared_area="common_area", assigned_to="Maintenance team"),
        )

        self.assertEqual("common_area", updated["shared_area"])
        self.assertEqual("Maintenance team", updated["assigned_to"])
        with self.assertRaises(HTTPException) as invalid_assessment:
            update_report(report["id"], Update(shared_area="yes"))
        self.assertEqual(400, invalid_assessment.exception.status_code)

    def test_existing_reports_schema_gets_optional_location_fields(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        with patch.object(db.config, "DB_PATH", legacy_path):
            with db.conn() as connection:
                connection.execute("""CREATE TABLE reports (
                    id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT, name TEXT, contact TEXT,
                    anonymous INTEGER, block TEXT, unit TEXT, town_council TEXT, picked_category TEXT,
                    text TEXT, media_type TEXT, media_file TEXT, frame_files TEXT, ai TEXT,
                    category TEXT, severity TEXT, status TEXT, assigned_to TEXT, staff_reply TEXT, history TEXT
                )""")
            db.init()
            with db.conn() as connection:
                columns = {row["name"] for row in connection.execute("PRAGMA table_info(reports)")}

        self.assertIn("location", columns)
        self.assertIn("shared_area", columns)

    def test_report_endpoint_requires_category_and_location(self):
        parameters = {
            "file": None,
            "text": "",
            "category": "",
            "block": "",
            "unit": "",
            "location": "",
            "town_council": "",
            "name": "",
            "contact": "",
            "anonymous": False,
        }
        with self.assertRaises(HTTPException) as missing_category:
            asyncio.run(create_report(**parameters))
        self.assertEqual(422, missing_category.exception.status_code)

        parameters["category"] = "leak"
        with self.assertRaises(HTTPException) as missing_location:
            asyncio.run(create_report(**parameters))
        self.assertEqual(422, missing_location.exception.status_code)

    def test_production_announcement_access_requires_council_token(self):
        with patch.object(db.config, "APP_ENV", "production"), patch.object(
            db.config, "COUNCIL_ADMIN_TOKEN", "test-token"
        ):
            with self.assertRaises(HTTPException) as missing:
                _require_council_access(None)
            self.assertEqual(401, missing.exception.status_code)
            with self.assertRaises(HTTPException) as invalid:
                _require_council_access("wrong-token")
            self.assertEqual(401, invalid.exception.status_code)
            self.assertIsNone(_require_council_access("test-token"))

    def test_home_redirects_to_sign_in_page(self):
        response = home()

        self.assertEqual("/static/login.html", response.headers["location"])

    def test_describe_media_analyses_photo_without_saving_media(self):
        success, encoded = cv2.imencode(".png", np.zeros((2, 2, 3), dtype=np.uint8))
        self.assertTrue(success)
        upload = UploadFile(
            filename="issue.png",
            file=io.BytesIO(encoded.tobytes()),
            headers=Headers({"content-type": "image/png"}),
        )
        result_value = {"description": "A damaged floor tile.", "engine": "test-model"}

        with patch("app.main.ai.analyse", return_value=result_value) as analyse:
            result = asyncio.run(describe_media(upload, text="Tile is loose", category="repair"))

        self.assertEqual(result_value, result["ai"])
        frames = analyse.call_args.args[0]
        self.assertEqual(1, len(frames))
        self.assertTrue(frames[0].startswith(b"\xff\xd8"))
        self.assertEqual("repair", analyse.call_args.kwargs["picked"])
        self.assertEqual("Tile is loose", analyse.call_args.kwargs["text"])

    def test_describe_media_analyses_video_frames_without_persisting_upload(self):
        video_bytes = b"temporary video bytes"
        upload = UploadFile(
            filename="issue.mp4",
            file=io.BytesIO(video_bytes),
            headers=Headers({"content-type": "video/mp4"}),
        )
        observed_paths = []
        result_value = {"description": "A damaged walkway.", "engine": "test-model"}

        def extract_frames(path):
            observed_paths.append(path)
            self.assertTrue(path.is_file())
            self.assertEqual(video_bytes, path.read_bytes())
            return [b"jpeg-frame"]

        with patch("app.main.media.video_frames", side_effect=extract_frames), patch(
            "app.main.ai.analyse", return_value=result_value
        ) as analyse:
            result = asyncio.run(describe_media(upload, text="Loose tiles", category="repair"))

        self.assertEqual(result_value, result["ai"])
        self.assertEqual(1, len(observed_paths))
        self.assertFalse(observed_paths[0].exists())
        analyse.assert_called_once_with(
            [b"jpeg-frame"],
            text="Loose tiles",
            picked="repair",
            is_video=True,
            filename="issue.mp4",
        )

    def test_describe_media_rejects_unsupported_media_and_invalid_image_data(self):
        unsupported_file = UploadFile(
            filename="issue.mp3",
            file=io.BytesIO(b"not an image or video"),
            headers=Headers({"content-type": "audio/mpeg"}),
        )
        with self.assertRaises(HTTPException) as unsupported:
            asyncio.run(describe_media(unsupported_file))
        self.assertEqual(415, unsupported.exception.status_code)

        invalid = UploadFile(
            filename="issue.png",
            file=io.BytesIO(b"not an image"),
            headers=Headers({"content-type": "image/png"}),
        )
        with self.assertRaises(HTTPException) as unreadable:
            asyncio.run(describe_media(invalid))
        self.assertEqual(400, unreadable.exception.status_code)

    def test_audio_transcription_returns_english_text(self):
        upload = UploadFile(
            filename="voice-note.webm",
            file=io.BytesIO(b"recorded audio"),
            headers=Headers({"content-type": "audio/webm"}),
        )

        with patch("app.main.ai.translate_audio_to_english", return_value="Water is leaking.") as translate:
            result = asyncio.run(transcribe_audio(upload))

        self.assertEqual({"text": "Water is leaking."}, result)
        translate.assert_called_once_with(b"recorded audio", "voice-note.webm", "audio/webm")

    def test_audio_transcription_maps_invalid_provider_key_to_actionable_error(self):
        upload = UploadFile(
            filename="voice-note.webm",
            file=io.BytesIO(b"recorded audio"),
            headers=Headers({"content-type": "audio/webm"}),
        )
        request = httpx.Request("POST", "https://provider.example/audio/translations")
        response = httpx.Response(401, request=request)
        provider_error = AuthenticationError("Invalid API key", response=response, body={})

        with patch("app.main.ai.translate_audio_to_english", side_effect=provider_error):
            with self.assertRaises(HTTPException) as invalid_key:
                asyncio.run(transcribe_audio(upload))

        self.assertEqual(502, invalid_key.exception.status_code)
        self.assertIn("AI_API_KEY", invalid_key.exception.detail)

    def test_audio_transcription_rejects_non_audio_files(self):
        upload = UploadFile(
            filename="issue.png",
            file=io.BytesIO(b"not audio"),
            headers=Headers({"content-type": "image/png"}),
        )

        with self.assertRaises(HTTPException) as unsupported:
            asyncio.run(transcribe_audio(upload))

        self.assertEqual(415, unsupported.exception.status_code)

    def test_translate_audio_uses_the_configured_openai_compatible_model(self):
        with patch("openai.OpenAI") as openai_client:
            openai_client.return_value.audio.translations.create.return_value = SimpleNamespace(text=" translated words ")

            result = ai.translate_audio_to_english(b"audio bytes", "voice-note.webm", "audio/webm")

        self.assertEqual("translated words", result)
        client_args = openai_client.call_args.kwargs
        self.assertEqual(ai.config.AI_BASE_URL, client_args["base_url"])
        self.assertTrue(client_args["api_key"])
        request = openai_client.return_value.audio.translations.create
        request.assert_called_once_with(
            model=ai.config.AI_AUDIO_TRANSLATION_MODEL,
            file=("voice-note.webm", b"audio bytes", "audio/webm"),
            response_format="json",
        )


if __name__ == "__main__":
    unittest.main()
