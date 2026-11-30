"""Tests for JobCrawler orchestration, tag filtering, and logging."""

from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from threading import Event

from job_crawler.crawler import JobCrawler
from job_crawler.logging_config import configure_logging
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.storage import JsonlJobStore


class _FakeSource(JobSource):
    def __init__(self, name: str, jobs: list[JobListing] | None = None, fail: bool = False) -> None:
        self._name = name
        self._jobs = jobs or []
        self._fail = fail

    @property
    def name(self) -> str:
        return self._name

    def fetch_jobs(self) -> list[JobListing]:
        if self._fail:
            raise SourceFetchError("simulated outage")
        return list(self._jobs)


class JobCrawlerTests(unittest.TestCase):
    @staticmethod
    def _close_root_handlers() -> None:
        root = logging.getLogger()
        for handler in list(root.handlers):
            root.removeHandler(handler)
            handler.close()

    def tearDown(self) -> None:
        self._close_root_handlers()

    def test_tag_filtering_logging_and_error_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                data_dir = Path(tmp_dir)
                log_file = data_dir / "crawler.log"
                configure_logging(log_file, level="INFO")

                store = JsonlJobStore(data_dir / "jobs.jsonl")
                good_source = _FakeSource(
                    "remoteok",
                    jobs=[
                        JobListing(
                            id="10",
                            source="remoteok",
                            title="Python Backend Dev",
                            company="Acme",
                            location="Remote",
                            tags=["Python", "Backend"],
                            url="https://remoteok.com/remote-jobs/10",
                        ),
                        JobListing(
                            id="11",
                            source="remoteok",
                            title="Sales Lead",
                            company="Acme",
                            location="Remote",
                            tags=["sales"],
                            url="https://remoteok.com/remote-jobs/11",
                        ),
                    ],
                )
                failing_source = _FakeSource("backup-source", fail=True)

                crawler = JobCrawler(
                    sources=[good_source, failing_source],
                    store=store,
                    tags=["python"],
                )
                summary = crawler.run_once()

                self.assertEqual(summary.fetched_count, 2)
                self.assertEqual(summary.filtered_count, 1)
                self.assertEqual(summary.new_count, 1)
                self.assertEqual(len(summary.errors), 1)

                log_contents = log_file.read_text(encoding="utf-8")
                self.assertIn("Fetched 2 jobs from remoteok", log_contents)
                self.assertIn("New job discovered [remoteok:10]", log_contents)
                self.assertIn("Source fetch failed: backup-source: simulated outage", log_contents)
            finally:
                # Close file handlers before TemporaryDirectory cleanup on Windows.
                self._close_root_handlers()

    def test_run_forever_stops_when_event_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            store = JsonlJobStore(Path(tmp_dir) / "jobs.jsonl")
            source = _FakeSource("remoteok", jobs=[])
            crawler = JobCrawler(sources=[source], store=store)

            stop_event = Event()
            stop_event.set()
            crawler.run_forever(interval_seconds=60, stop_event=stop_event)
            self.assertEqual(store.known_count, 0)


if __name__ == "__main__":
    unittest.main()
