"""Tests for SqliteJobStore indexing, deduplication, updates, and expiry cleanup."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from job_crawler.database import SqliteJobStore
from job_crawler.models import JobListing


class SqliteJobStoreTests(unittest.TestCase):
    def test_upsert_deduplication_updates_and_unknown_deadline_flagging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "jobs.db"
            store = SqliteJobStore(db_path)
            try:
                job1 = JobListing(
                    id="100",
                    source="himalayas",
                    title="Backend Engineer",
                    company="CloudCo",
                    location="Remote",
                    salary="$120,000",
                    application_deadline="2026-12-20T23:59:59Z",
                    url="https://himalayas.app/jobs/100",
                    apply_url="https://himalayas.app/jobs/100/apply",
                )
                job2 = JobListing(
                    id="101",
                    source="remoteok",
                    title="Platform Engineer",
                    company="InfraCo",
                    location="Worldwide",
                    application_deadline=None,
                    url="https://remoteok.com/remote-jobs/101",
                    apply_url="https://remoteok.com/l/101",
                )
                # Duplicate of job1 in same batch should be deduplicated.
                job1_dup = JobListing(
                    id="100",
                    source="himalayas",
                    title="Backend Engineer",
                    company="CloudCo",
                    location="Remote",
                )

                res1 = store.upsert_jobs([job1, job1_dup, job2])
                self.assertEqual(len(res1.inserted), 2)
                self.assertEqual(res1.updated_count, 0)
                self.assertEqual(store.known_count, 2)

                stats = store.get_stats()
                self.assertEqual(stats["by_deadline_status"]["known"], 1)
                self.assertEqual(stats["by_deadline_status"]["unknown"], 1)

                # Update salary on job1 and re-upsert.
                job1_updated = JobListing(
                    id="100",
                    source="himalayas",
                    title="Backend Engineer",
                    company="CloudCo",
                    location="Remote",
                    salary="$140,000",
                    application_deadline="2026-12-20T23:59:59Z",
                    url="https://himalayas.app/jobs/100",
                    apply_url="https://himalayas.app/jobs/100/apply",
                )
                res2 = store.upsert_jobs([job1_updated, job2])
                self.assertEqual(len(res2.inserted), 0)
                self.assertEqual(res2.updated_count, 1)
                self.assertEqual(res2.unchanged_count, 1)

                queried = store.query_jobs(source="himalayas")
                self.assertEqual(len(queried), 1)
                self.assertEqual(queried[0].salary, "$140,000")
            finally:
                store.close()

    def test_purge_expired_removes_only_past_deadlines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "jobs.db"
            store = SqliteJobStore(db_path)
            try:
                past_job = JobListing(
                    id="old-1",
                    source="himalayas",
                    title="Expired Role",
                    company="OldCo",
                    location="Remote",
                    application_deadline="2026-11-20T23:59:59Z",
                )
                future_job = JobListing(
                    id="new-1",
                    source="himalayas",
                    title="Active Role",
                    company="NewCo",
                    location="Remote",
                    application_deadline="2026-12-20T23:59:59Z",
                )
                unknown_job = JobListing(
                    id="unk-1",
                    source="remoteok",
                    title="Unknown Deadline Role",
                    company="FlexCo",
                    location="Remote",
                    application_deadline=None,
                )
                store.upsert_jobs([past_job, future_job, unknown_job])
                self.assertEqual(store.known_count, 3)

                purged = store.purge_expired(
                    now=datetime(2026, 11, 29, 0, 0, 0, tzinfo=timezone.utc)
                )
                self.assertEqual(purged, 1)
                self.assertEqual(store.known_count, 2)
                remaining_ids = {j.id for j in store.query_jobs()}
                self.assertEqual(remaining_ids, {"new-1", "unk-1"})
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
