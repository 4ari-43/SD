"""Data models for normalized job listings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Return the current UTC timestamp as an ISO-8601 string with Z suffix."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class JobListing:
    """Normalized representation of a remote job listing."""

    id: str
    source: str
    title: str
    company: str
    location: str
    tags: list[str] = field(default_factory=list)
    salary: str | None = None
    description: str = ""
    posted_at: str = ""
    application_deadline: str | None = None
    deadline_status: str = "unknown"  # "known" or "unknown"
    url: str = ""
    apply_url: str = ""
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self) -> None:
        if self.application_deadline:
            self.deadline_status = "known"
        elif self.deadline_status not in {"known", "unknown"}:
            self.deadline_status = "unknown"

    @property
    def dedup_key(self) -> tuple[str, str]:
        """Return a source-scoped deduplication key."""
        return (self.source, str(self.id))

    def to_dict(self) -> dict[str, Any]:
        """Serialize the listing to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JobListing:
        """Deserialize a JobListing from a dictionary."""
        deadline = data.get("application_deadline")
        return cls(
            id=str(data["id"]),
            source=str(data.get("source", "remoteok")),
            title=str(data.get("title", "")),
            company=str(data.get("company", "")),
            location=str(data.get("location", "")),
            tags=[str(tag) for tag in (data.get("tags") or [])],
            salary=data.get("salary"),
            description=str(data.get("description", "")),
            posted_at=str(data.get("posted_at", "")),
            application_deadline=str(deadline) if deadline else None,
            deadline_status=str(
                data.get("deadline_status") or ("known" if deadline else "unknown")
            ),
            url=str(data.get("url", "")),
            apply_url=str(data.get("apply_url", "")),
            first_seen_at=data.get("first_seen_at"),
            last_seen_at=data.get("last_seen_at"),
            updated_at=data.get("updated_at"),
        )
