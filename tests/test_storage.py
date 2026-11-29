"""Tests for JsonlJobStore persistence and deduplication."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from job_crawler.models import JobListing
from job_crawler.storage import JsonlJobStore


class JsonlJobStoreTests(unittest.TestCase):
    def test_append_only_and_deduplication_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            jobs_file = Path(tmp_dir) / "jobs.jsonl"
            store1 = JsonlJobStore(jobs_file)

            job_a = JobListing(
                id="1",
                source="remoteok",
                title="Python Engineer",
                company="Alpha",
                location="Remote",
                tags=["python"],
                url="https://remoteok.com/remote-jobs/1",
                apply_url="https://remoteok.com/l/1",
            )
            job_b = JobListing(
                id="2",
                source="remoteok",
                title="Go Engineer",
                company="Beta",
                location="Remote",
                tags=["golang"],
                url="https://remoteok.com/remote-jobs/2",
                apply_url="https://remoteok.com/l/2",
            )
            job_a_dup = JobListing(
                id="1",
                source="remoteok",
                title="Python Engineer (Duplicate)",
                company="Alpha",
                location="Remote",
            )

            saved1 = store1.save_new([job_a, job_a_dup, job_b])
            self.assertEqual([j.id for j in saved1], ["1", "2"])
            self.assertTrue(saved1[0].first_seen_at.endswith("Z"))

            # Reload store from disk to verify existing IDs are preserved and not overwritten.
            store2 = JsonlJobStore(jobs_file)
            self.assertEqual(store2.known_count, 2)

            job_c = JobListing(
                id="3",
                source="remoteok",
                title="Data Engineer",
                company="Gamma",
                location="Remote",
            )
            saved2 = store2.save_new([job_a, job_c])
            self.assertEqual([j.id for j in saved2], ["3"])

            lines = jobs_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            records = [json.loads(line) for line in lines]
            self.assertEqual([r["id"] for r in records], ["1", "2", "3"])
            self.assertEqual(records[0]["first_seen_at"], saved1[0].first_seen_at)


if __name__ == "__main__":
    unittest.main()
