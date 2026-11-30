"""Convert SQLite change records into versioned OpenSearch imports."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from job_crawler.database import SqliteJobStore
from job_crawler.deadlines import parse_datetime_utc

ROOT = Path(__file__).resolve().parents[3]
logger = logging.getLogger(__name__)


class DescriptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        elif tag in {"br", "p", "li", "div", "ul", "ol", "h1", "h2", "h3"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        elif tag in {"p", "li", "div", "ul", "ol", "h1", "h2", "h3"}:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(text: str, limit: int) -> str:
    normalized = " ".join(unicodedata.normalize("NFKC", text).split())
    # The TypeScript validator measures UTF-16 code units.
    return normalized.encode("utf-16-le")[: limit * 2].decode("utf-16-le", "ignore").strip()


def web_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username
            and parsed.password is None and parsed.port != 0 and not re.search(r"\s|\\", value)
            and len(value.encode("utf-16-le")) <= 4096
        ):
            return value
    except ValueError:
        pass
    return None


def timestamp(value: str | None) -> str | None:
    date = parse_datetime_utc(value)
    return date.isoformat(timespec="milliseconds").replace("+00:00", "Z") if date else None


def compensation(value: str | None) -> dict:
    if not value:
        return {}
    label = clean(value, 250)
    result: dict = {"label": label} if label else {}
    # Only structured thresholds with an explicit currency and time basis.
    amount = r"(\d[\d,]*(?:\.\d+)?)\s*([kK]?)"
    match = re.fullmatch(
        rf"(USD|CAD|AUD|EUR|GBP)\s+{amount}(?:\s*[-–]\s*(?:\1\s+)?{amount})?\s*(?:/|per)\s*(hour|month|year)",
        label,
    )
    if match:
        currency, low, low_unit, high, high_unit, period = match.groups()
        minimum = float(low.replace(",", "")) * (1000 if low_unit else 1)
        maximum = float(high.replace(",", "")) * (1000 if high_unit else 1) if high else None
        if maximum is None or maximum >= minimum:
            result.update(currency=currency, period=period, minimum=minimum)
            if maximum is not None:
                result["maximum"] = maximum
    return result


def listing_event(row: dict) -> dict:
    source = row["source"]
    identity = json.dumps([source, row["external_id"]], ensure_ascii=False, separators=(",", ":"))
    event = {
        "id": "crawl-" + hashlib.sha256(identity.encode()).hexdigest(),
        "source": source,
        "sourceVersion": row["version"],
        "updatedAt": timestamp(row["change_time"]),
        "status": "deleted" if row["id"] is None else "active",
    }
    if row["id"] is None:
        return event

    tags = list(dict.fromkeys(filter(None, (clean(tag, 100) for tag in json.loads(row["tags_json"])))))
    title = clean(row["title"], 250)
    description = DescriptionParser()
    description.feed(row["description"])
    description.close()
    original_url = web_url(row["url"])
    apply_url = web_url(row["apply_url"])
    if source != "himalayas":
        apply_url = apply_url or original_url
    source_url = original_url or ("https://himalayas.app/" if source == "himalayas" else apply_url)
    category = next((tag for tag in tags if tag.casefold() not in {
        "remote", "full time", "full-time", "part time", "part-time", "intern", "internship", "contract",
    }), "General")
    internship = bool(re.search(r"\b(?:intern|internship)\b", title, re.IGNORECASE)) or any(
        tag.casefold() in {"intern", "internship"} for tag in tags
    )
    event.update(
        title=title,
        organization=clean(row["company"], 250) or "Company not listed",
        location=clean(row["location"], 250) or "Remote",
        mode="Remote",
        type="Internship" if internship else "Job",
        description=clean("".join(description.parts), 40000) or "Description not provided by the source.",
        category=category,
        skills=tags[:50],
        canonicalUrl=apply_url or original_url,
        sourceUrl=source_url,
        applyUrl=apply_url,
        postedAt=timestamp(row["posted_at"]),
        deadlineAt=timestamp(row["application_deadline"]),
        compensation=compensation(row["salary"]),
    )
    return event


def sync_search(store: SqliteJobStore, target: str | None = None, preview: bool = False) -> int:
    store.purge_expired()
    after = 0
    count = 0
    while rows := store.search_changes(after):
        after = rows[-1]["version"]
        events = []
        for row in rows:
            try:
                events.append(json.dumps(listing_event(row), ensure_ascii=False, allow_nan=False))
            except (ValueError, TypeError, AttributeError) as exc:
                logger.error("Invalid search change %s:%s: %s", row["source"], row["external_id"], exc)
        if not events:
            continue
        command = ["node", "--env-file-if-exists=.env.local", "scripts/search/index.ts", "sync"]
        if target:
            command.append(target)
        result = subprocess.run(
            command, cwd=ROOT, input="\n".join(events), encoding="utf-8",
            stdout=subprocess.PIPE, check=True, timeout=90,
        )
        acknowledged = json.loads(result.stdout)
        count += len(acknowledged)
        if not preview:
            store.acknowledge_search_changes(acknowledged)
    logger.info("Search sync confirmed %d changes", count)
    return count
