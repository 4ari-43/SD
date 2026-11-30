"""Persistent SQLite database storage with indexing, deduplication, and updates."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from job_crawler.deadlines import is_deadline_expired
from job_crawler.models import JobListing, utc_now_iso


@dataclass
class UpsertResult:
    """Result counts and newly inserted listings from a database upsert batch."""

    inserted: list[JobListing]
    updated_count: int
    unchanged_count: int


class SqliteJobStore:
    """SQLite-backed persistent job store with indexes, upserts, and expiry cleanup."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._configure_connection()
        self._create_schema()

    def _configure_connection(self) -> None:
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")

    def _create_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT 'Remote',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    salary TEXT,
                    description TEXT NOT NULL DEFAULT '',
                    posted_at TEXT NOT NULL DEFAULT '',
                    application_deadline TEXT,
                    deadline_status TEXT NOT NULL DEFAULT 'unknown'
                        CHECK (deadline_status IN ('known', 'unknown')),
                    url TEXT NOT NULL DEFAULT '',
                    apply_url TEXT NOT NULL DEFAULT '',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(source, external_id)
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_source
                    ON jobs(source);
                CREATE INDEX IF NOT EXISTS idx_jobs_deadline
                    ON jobs(application_deadline);
                CREATE INDEX IF NOT EXISTS idx_jobs_deadline_status
                    ON jobs(deadline_status);
                CREATE INDEX IF NOT EXISTS idx_jobs_posted_at
                    ON jobs(posted_at);
                CREATE INDEX IF NOT EXISTS idx_jobs_first_seen_at
                    ON jobs(first_seen_at);
                CREATE INDEX IF NOT EXISTS idx_jobs_apply_url
                    ON jobs(apply_url);
                CREATE INDEX IF NOT EXISTS idx_jobs_company
                    ON jobs(company);

                CREATE TABLE IF NOT EXISTS crawl_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    sources_json TEXT NOT NULL,
                    fetched_count INTEGER NOT NULL DEFAULT 0,
                    expired_filtered_count INTEGER NOT NULL DEFAULT 0,
                    inserted_count INTEGER NOT NULL DEFAULT 0,
                    updated_count INTEGER NOT NULL DEFAULT 0,
                    expired_purged_count INTEGER NOT NULL DEFAULT 0,
                    errors_count INTEGER NOT NULL DEFAULT 0
                );
                """
            )

    @property
    def known_count(self) -> int:
        """Return total number of active jobs currently stored."""
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
        return int(row["cnt"]) if row else 0

    def upsert_jobs(self, listings: list[JobListing]) -> UpsertResult:
        """Insert new jobs and update existing jobs when fields change."""
        now = utc_now_iso()
        inserted: list[JobListing] = []
        updated_count = 0
        unchanged_count = 0

        # Deduplicate within the incoming batch first by (source, external_id).
        deduped: dict[tuple[str, str], JobListing] = {}
        for listing in listings:
            key = listing.dedup_key
            if key not in deduped:
                deduped[key] = listing

        with self._conn:
            for listing in deduped.values():
                tags_json = json.dumps(listing.tags, ensure_ascii=False)
                deadline_status = "known" if listing.application_deadline else "unknown"
                listing.deadline_status = deadline_status

                existing = self._conn.execute(
                    """
                    SELECT title, company, location, tags_json, salary, description,
                           posted_at, application_deadline, deadline_status, url, apply_url,
                           first_seen_at
                    FROM jobs
                    WHERE source = ? AND external_id = ?
                    """,
                    (listing.source, listing.id),
                ).fetchone()

                if existing is None:
                    first_seen = listing.first_seen_at or now
                    listing.first_seen_at = first_seen
                    listing.last_seen_at = now
                    listing.updated_at = now
                    self._conn.execute(
                        """
                        INSERT INTO jobs (
                            source, external_id, title, company, location, tags_json,
                            salary, description, posted_at, application_deadline,
                            deadline_status, url, apply_url, first_seen_at,
                            last_seen_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            listing.source,
                            listing.id,
                            listing.title,
                            listing.company,
                            listing.location,
                            tags_json,
                            listing.salary,
                            listing.description,
                            listing.posted_at,
                            listing.application_deadline,
                            deadline_status,
                            listing.url,
                            listing.apply_url,
                            first_seen,
                            now,
                            now,
                        ),
                    )
                    inserted.append(listing)
                else:
                    changed = any(
                        (
                            existing["title"] != listing.title,
                            existing["company"] != listing.company,
                            existing["location"] != listing.location,
                            existing["tags_json"] != tags_json,
                            existing["salary"] != listing.salary,
                            existing["description"] != listing.description,
                            existing["posted_at"] != listing.posted_at,
                            existing["application_deadline"] != listing.application_deadline,
                            existing["deadline_status"] != deadline_status,
                            existing["url"] != listing.url,
                            existing["apply_url"] != listing.apply_url,
                        )
                    )
                    if changed:
                        self._conn.execute(
                            """
                            UPDATE jobs
                            SET title = ?, company = ?, location = ?, tags_json = ?,
                                salary = ?, description = ?, posted_at = ?,
                                application_deadline = ?, deadline_status = ?,
                                url = ?, apply_url = ?, last_seen_at = ?, updated_at = ?
                            WHERE source = ? AND external_id = ?
                            """,
                            (
                                listing.title,
                                listing.company,
                                listing.location,
                                tags_json,
                                listing.salary,
                                listing.description,
                                listing.posted_at,
                                listing.application_deadline,
                                deadline_status,
                                listing.url,
                                listing.apply_url,
                                now,
                                now,
                                listing.source,
                                listing.id,
                            ),
                        )
                        updated_count += 1
                    else:
                        self._conn.execute(
                            "UPDATE jobs SET last_seen_at = ? WHERE source = ? AND external_id = ?",
                            (now, listing.source, listing.id),
                        )
                        unchanged_count += 1

        return UpsertResult(
            inserted=inserted,
            updated_count=updated_count,
            unchanged_count=unchanged_count,
        )

    def purge_expired(self, now: datetime | None = None) -> int:
        """Delete stored jobs whose known application deadline has passed."""
        reference = now or datetime.now(timezone.utc)
        rows = self._conn.execute(
            "SELECT id, application_deadline FROM jobs WHERE application_deadline IS NOT NULL"
        ).fetchall()
        expired_ids = [
            int(row["id"])
            for row in rows
            if is_deadline_expired(row["application_deadline"], now=reference)
        ]
        if not expired_ids:
            return 0

        placeholders = ",".join("?" for _ in expired_ids)
        with self._conn:
            self._conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                expired_ids,
            )
        return len(expired_ids)

    def record_crawl_run(
        self,
        *,
        started_at: str,
        finished_at: str,
        sources: list[str],
        fetched_count: int,
        expired_filtered_count: int,
        inserted_count: int,
        updated_count: int,
        expired_purged_count: int,
        errors_count: int,
    ) -> None:
        """Persist crawl run metrics into crawl_runs."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO crawl_runs (
                    started_at, finished_at, sources_json, fetched_count,
                    expired_filtered_count, inserted_count, updated_count,
                    expired_purged_count, errors_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    started_at,
                    finished_at,
                    json.dumps(sources),
                    fetched_count,
                    expired_filtered_count,
                    inserted_count,
                    updated_count,
                    expired_purged_count,
                    errors_count,
                ),
            )

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate counts by source and deadline status."""
        total = self.known_count
        by_source_rows = self._conn.execute(
            "SELECT source, COUNT(*) AS cnt FROM jobs GROUP BY source ORDER BY cnt DESC"
        ).fetchall()
        by_deadline_rows = self._conn.execute(
            "SELECT deadline_status, COUNT(*) AS cnt FROM jobs GROUP BY deadline_status"
        ).fetchall()
        return {
            "total_jobs": total,
            "by_source": {row["source"]: int(row["cnt"]) for row in by_source_rows},
            "by_deadline_status": {
                row["deadline_status"]: int(row["cnt"]) for row in by_deadline_rows
            },
        }

    def query_jobs(
        self,
        *,
        source: str | None = None,
        deadline_status: str | None = None,
        limit: int = 50,
    ) -> list[JobListing]:
        """Query stored jobs ordered by most recently seen."""
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source = ?")
            params.append(source)
        if deadline_status:
            clauses.append("deadline_status = ?")
            params.append(deadline_status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"""
            SELECT source, external_id, title, company, location, tags_json,
                   salary, description, posted_at, application_deadline,
                   deadline_status, url, apply_url, first_seen_at,
                   last_seen_at, updated_at
            FROM jobs
            {where_sql}
            ORDER BY first_seen_at DESC, id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

        results: list[JobListing] = []
        for row in rows:
            results.append(
                JobListing(
                    id=str(row["external_id"]),
                    source=str(row["source"]),
                    title=str(row["title"]),
                    company=str(row["company"]),
                    location=str(row["location"]),
                    tags=json.loads(row["tags_json"] or "[]"),
                    salary=row["salary"],
                    description=str(row["description"]),
                    posted_at=str(row["posted_at"]),
                    application_deadline=row["application_deadline"],
                    deadline_status=str(row["deadline_status"]),
                    url=str(row["url"]),
                    apply_url=str(row["apply_url"]),
                    first_seen_at=row["first_seen_at"],
                    last_seen_at=row["last_seen_at"],
                    updated_at=row["updated_at"],
                )
            )
        return results

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
