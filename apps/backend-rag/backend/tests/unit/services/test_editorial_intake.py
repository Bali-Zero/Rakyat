"""Fault/retry tests run without external services: python -m unittest discover."""

import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend.services import editorial_intake as intake


class Writer:
    def __init__(self, base):
        self.base_staging_dir = base
        self.writes = 0
        for kind in ("news", "visa"):
            (base / kind).mkdir()

    def get_staging_dir(self, kind):
        return self.base_staging_dir / kind

    def save_staging_item(self, kind, item_id, data):
        self.writes += 1
        path = self.get_staging_dir(kind) / (item_id + ".json")
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data))
        temporary.replace(path)
        return path


class EditorialIntakeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.writer = Writer(Path(self.directory.name))
        self.payload = {
            "title": "Public source report",
            "content": "Public editorial copy. " * 12,
            "source_url": "https://example.org/report?a=1",
            "source_name": "Synthetic public source",
            "category": "business",
            "slug": "public-report",
            "seo_title": "Public source report",
            "seo_description": "A public report for editorial review before publication.",
            "cover_image_alt": "Public report illustration",
            "published_at": "2026-12-16",
        }

    def submit(self, key="request-0001", **changes):
        return intake.import_editorial_draft(self.writer, {**self.payload, **changes}, key)

    def test_creates_one_pending_draft_without_cover_or_publish_state(self):
        result = self.submit()
        item = json.loads(
            (self.writer.get_staging_dir("news") / (result["item_id"] + ".json")).read_text()
        )
        self.assertEqual(item["status"], "pending")
        for field in ("published_url", "cover_image_base64", "fact_check", "position"):
            self.assertNotIn(field, item)
        self.assertEqual(item["content"], self.payload["content"])
        self.assertFalse(result["duplicate"])
        self.assertEqual(set(result), {"success", "item_id", "duplicate", "status"})

    def test_retry_same_request_does_not_rewrite(self):
        first = self.submit()
        second = self.submit()
        self.assertEqual(first["item_id"], second["item_id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.writer.writes, 1)

    def test_key_reuse_with_changed_copy_refuses(self):
        self.submit()
        with self.assertRaisesRegex(intake.IntakeConflict, "payload_conflict"):
            self.submit(title="Changed title")
        self.assertEqual(self.writer.writes, 1)

    def test_new_key_same_source_preserves_existing_copy(self):
        first = self.submit()
        second = self.submit("request-0002", title="Changed title")
        self.assertEqual(first["item_id"], second["item_id"])
        self.assertEqual(self.writer.writes, 1)

    def test_fragment_and_host_case_do_not_create_another_article(self):
        first = self.submit()
        second = self.submit("request-0002", source_url="https://EXAMPLE.ORG/report?a=1#section")
        self.assertEqual(first["item_id"], second["item_id"])
        self.assertEqual(self.writer.writes, 1)

    def test_meaningful_query_is_not_discarded(self):
        first = self.submit()
        second = self.submit("request-0002", source_url="https://example.org/report?a=2")
        self.assertNotEqual(first["item_id"], second["item_id"])

    def test_old_archived_publication_is_reused(self):
        root = self.writer.get_staging_dir("news") / "archived" / "published"
        root.mkdir(parents=True)
        existing = {
            **self.payload,
            "item_id": "news_existing",
            "status": "published",
            "detected_at": "2020-01-01",
        }
        path = root / "news_existing.json"
        path.write_text(json.dumps(existing))
        before = path.read_bytes()
        result = self.submit()
        self.assertEqual(result["item_id"], "news_existing")
        self.assertEqual(result["status"], "published")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.writer.writes, 0)

    def test_archive_location_overrides_stale_pending_status(self):
        for decision in ("rejected", "approved", "published", "legacy"):
            with self.subTest(decision=decision):
                root = self.writer.get_staging_dir("news") / "archived" / decision
                root.mkdir(parents=True)
                path = root / "news_existing.json"
                path.write_text(
                    json.dumps({**self.payload, "item_id": "news_existing", "status": "pending"})
                )
                before = path.read_bytes()
                result = self.submit("request-" + decision)
                self.assertEqual(result["status"], decision if decision != "legacy" else "archived")
                self.assertEqual(result["item_id"], "news_existing")
                self.assertTrue(result["duplicate"])
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(self.writer.writes, 0)
                path.unlink()

    def test_later_scrape_finds_imported_source_after_age_and_archive(self):
        first = self.submit()
        source = self.writer.get_staging_dir("news") / (first["item_id"] + ".json")
        item = json.loads(source.read_text())
        item["detected_at"] = "2020-01-01"
        source.write_text(json.dumps(item))
        found = intake.find_imported_source(
            self.writer.base_staging_dir, "https://EXAMPLE.ORG/report?a=1#section"
        )
        self.assertEqual(found["item_id"], first["item_id"])
        archive = source.parent / "archived" / "rejected"
        archive.mkdir(parents=True)
        source.rename(archive / source.name)
        found = intake.find_imported_source(
            self.writer.base_staging_dir, "https://EXAMPLE.ORG/report?a=1#section"
        )
        self.assertEqual(found["status"], "rejected")
        self.assertEqual(self.writer.writes, 1)

    def test_scraper_import_lookup_preserves_legacy_retention(self):
        path = self.writer.get_staging_dir("news") / "news_legacy.json"
        path.write_text(json.dumps({**self.payload, "item_id": "news_legacy"}))
        self.assertIsNone(
            intake.find_imported_source(self.writer.base_staging_dir, self.payload["source_url"])
        )

    def test_scraper_import_lookup_rejects_corrupt_import(self):
        result = self.submit()
        path = self.writer.get_staging_dir("news") / (result["item_id"] + ".json")
        path.write_text("{")
        with self.assertRaises(intake.IntakeUnavailable):
            intake.find_imported_source(self.writer.base_staging_dir, self.payload["source_url"])

    def test_source_in_visa_queue_refuses_without_move(self):
        path = self.writer.get_staging_dir("visa") / "visa_existing.json"
        path.write_text(json.dumps({**self.payload, "item_id": "visa_existing"}))
        with self.assertRaisesRegex(intake.IntakeConflict, "destination_conflict"):
            self.submit()
        self.assertTrue(path.exists())
        self.assertEqual(self.writer.writes, 0)

    def test_ambiguous_source_refuses(self):
        for n in (1, 2):
            (self.writer.get_staging_dir("news") / f"news_{n}.json").write_text(
                json.dumps({**self.payload, "item_id": f"news_{n}"})
            )
        with self.assertRaisesRegex(intake.IntakeConflict, "multiple_source"):
            self.submit()
        self.assertEqual(self.writer.writes, 0)

    def test_corrupt_storage_does_not_mean_empty_queue(self):
        (self.writer.get_staging_dir("news") / "broken.json").write_text("{")
        with self.assertRaises(intake.IntakeUnavailable):
            self.submit()
        self.assertEqual(self.writer.writes, 0)

    def test_unreadable_directory_does_not_mean_empty_queue(self):
        original = Path.iterdir
        denied = self.writer.get_staging_dir("news")

        def listing(path):
            if path == denied:
                raise PermissionError("cannot enumerate")
            return original(path)

        with patch.object(Path, "iterdir", listing):
            with self.assertRaises(intake.IntakeUnavailable):
                self.submit()
        self.assertEqual(self.writer.writes, 0)

    def test_unreadable_archive_does_not_mean_no_old_publication(self):
        original = Path.iterdir
        denied = self.writer.get_staging_dir("news") / "archived" / "published"
        denied.mkdir(parents=True)

        def listing(path):
            if path == denied:
                raise PermissionError("cannot enumerate archive")
            return original(path)

        with patch.object(Path, "iterdir", listing):
            with self.assertRaises(intake.IntakeUnavailable):
                self.submit()
        self.assertEqual(self.writer.writes, 0)

    def test_completed_receipt_with_missing_article_refuses_recreation(self):
        first = self.submit()
        (self.writer.get_staging_dir("news") / (first["item_id"] + ".json")).unlink()
        with self.assertRaisesRegex(intake.IntakeConflict, "completed_item_missing"):
            self.submit()
        self.assertEqual(self.writer.writes, 1)

    def test_invalid_receipt_state_refuses(self):
        self.submit()
        path = next((self.writer.base_staging_dir / ".editorial-intake").glob("*.json"))
        receipt = json.loads(path.read_text())
        receipt["state"] = "unexpected"
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(intake.IntakeUnavailable, "invalid_intake_receipt"):
            self.submit()
        self.assertEqual(self.writer.writes, 1)

    def test_failed_writer_resumes_same_reserved_identity(self):
        with patch.object(self.writer, "save_staging_item", side_effect=OSError("temporary")):
            with self.assertRaises(OSError):
                self.submit()
        receipt = next((self.writer.base_staging_dir / ".editorial-intake").glob("*.json"))
        reserved = json.loads(receipt.read_text())["item_id"]
        self.assertEqual(self.submit()["item_id"], reserved)
        self.assertEqual(self.writer.writes, 1)

    def test_crash_after_write_before_receipt_does_not_duplicate(self):
        original = intake._receipt

        def fail_completed(path, data):
            if data["state"] == "completed":
                raise OSError("interrupted after canonical write")
            original(path, data)

        with patch.object(intake, "_receipt", side_effect=fail_completed):
            with self.assertRaises(OSError):
                self.submit()
        self.assertTrue(self.submit()["duplicate"])
        self.assertEqual(self.writer.writes, 1)

    def test_parallel_distinct_keys_same_source_write_once(self):
        def run(n):
            for _ in range(100):
                try:
                    return self.submit(f"parallel-{n:04}")
                except intake.IntakeConflict as exc:
                    if str(exc) != "intake_busy":
                        raise
                    time.sleep(0.005)
            self.fail("lock did not settle")

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(run, range(16)))
        self.assertEqual(len({r["item_id"] for r in results}), 1)
        self.assertEqual(self.writer.writes, 1)

    def test_scraper_lock_refuses_concurrent_import(self):
        with intake.intake_lock(self.writer.base_staging_dir):
            with self.assertRaisesRegex(intake.IntakeConflict, "intake_busy"):
                self.submit()
        self.assertEqual(self.writer.writes, 0)

    def test_bad_keys_and_nonpublic_urls_do_not_write(self):
        for key in ("../request", "short", "a" * 65):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.submit(key)
        for url in (
            "file:///etc/passwd",
            "https://localhost/a",
            "https://127.0.0.1/a",
            "https://host.local/a",
            "https://a:b@example.org/a",
            "https://example.org:999/a",
            "https://example.org/\nsecret",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.submit(source_url=url)
        self.assertEqual(self.writer.writes, 0)


if __name__ == "__main__":
    unittest.main()
