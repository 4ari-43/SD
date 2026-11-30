"""Tag and listing filtering utilities."""

from __future__ import annotations

from collections.abc import Iterable

from job_crawler.models import JobListing


def normalize_tags(tags: Iterable[str] | None) -> list[str]:
    """Normalize a collection of tag strings to lowercase, stripped, unique values."""
    if not tags:
        return []
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in tags:
        tag = raw.strip().lower()
        if tag and tag not in seen:
            seen.add(tag)
            normalized.append(tag)
    return normalized


def matches_tags(listing: JobListing, required_tags: list[str]) -> bool:
    """Return True if no tags are required or the listing matches at least one tag."""
    if not required_tags:
        return True
    listing_tags = {tag.strip().lower() for tag in listing.tags if tag}
    return bool(listing_tags.intersection(required_tags))
