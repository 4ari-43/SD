from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from job_crawler.database import SqliteJobStore
from job_crawler.models import JobListing
from job_crawler.search_sync import listing_event, sync_search


class SearchSyncTest(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "jobs.db"
        self.store = SqliteJobStore(self.path)
        self.addCleanup(self.store.close)

    def test_change_versions_follow_meaningful_edits_and_expiry(self):
        job = JobListing("intern/job#1", "himalayas", "Engineering Intern", "Acme", "Bangladesh",
                         tags=["Engineering"], description="<p>Python &amp; C++</p><script>hidden</script>",
                         salary="USD 40 / hour", posted_at="Sat, 21 Nov 2026 01:02:03 GMT",
                         application_deadline="2027-01-01T00:00:00Z",
                         url="https://himalayas.app/jobs/1", apply_url="https://himalayas.app/jobs/1?tag=test")
        self.store.upsert_jobs([job])
        initial = listing_event(self.store.search_changes()[0])
        self.assertEqual(initial["type"], "Internship")
        self.assertEqual(initial["description"], "Python & C++")
        self.assertEqual(initial["postedAt"], "2026-11-21T01:02:03.000Z")
        self.assertEqual(initial["applyUrl"], job.apply_url)
        self.assertEqual(initial["compensation"]["minimum"], 40)
        self.store.upsert_jobs([job])
        self.assertEqual(listing_event(self.store.search_changes()[0]), initial)

        job.title = "Engineering Intern, Backend"
        self.store.upsert_jobs([job])
        self.store.acknowledge_search_changes([initial["sourceVersion"]])
        edited = listing_event(self.store.search_changes()[0])
        self.assertGreater(edited["sourceVersion"], initial["sourceVersion"])
        self.assertEqual(self.store.purge_expired(datetime(2027, 1, 2, tzinfo=timezone.utc)), 1)
        deleted = listing_event(self.store.search_changes()[0])
        self.assertEqual(deleted["id"], edited["id"])
        self.assertEqual(deleted["status"], "deleted")
        self.assertGreater(deleted["sourceVersion"], edited["sourceVersion"])

    def test_open_search_outage_and_malformed_record_preserve_pending_changes(self):
        self.store.upsert_jobs([
            JobListing("bad", "rss", "Malformed record", "Acme", "Remote"),
            JobListing("good", "rss", "Frontend Engineer", "Acme", "Remote"),
        ])
        with self.store._conn:
            self.store._conn.execute("UPDATE jobs SET tags_json='malformed' WHERE external_id='bad'")

        with patch("job_crawler.search_sync.subprocess.run", side_effect=subprocess.CalledProcessError(1, "node")):
            with self.assertRaises(subprocess.CalledProcessError):
                sync_search(self.store)
        self.assertEqual(len(self.store.search_changes()), 2)

        def confirm(command, **kwargs):
            items = [json.loads(line) for line in kwargs["input"].splitlines()]
            self.assertEqual([item["title"] for item in items], ["Frontend Engineer"])
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps([items[0]["sourceVersion"]]))

        with patch("job_crawler.search_sync.subprocess.run", side_effect=confirm):
            self.assertEqual(sync_search(self.store, "staging", preview=True), 1)
            self.assertEqual(len(self.store.search_changes()), 2)
            self.assertEqual(sync_search(self.store), 1)
        self.assertEqual([row["external_id"] for row in self.store.search_changes()], ["bad"])

    def test_existing_database_backfills_once_and_rate_limits_persist(self):
        self.store.upsert_jobs([JobListing("old", "rss", "Engineer", "Acme", "Remote")])
        self.store.acknowledge_search_changes([self.store.search_changes()[0]["version"]])
        with self.store._conn:
            self.store._conn.execute("DELETE FROM search_migration")
        second = SqliteJobStore(self.path)
        self.addCleanup(second.close)
        self.assertEqual([row["external_id"] for row in second.search_changes()], ["old"])
        self.assertTrue(self.store.claim_source("remotive", 21600))
        self.assertFalse(second.claim_source("remotive", 21600))
