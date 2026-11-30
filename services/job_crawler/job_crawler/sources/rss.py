"""Generic RSS 2.0 and Atom feed job source."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from typing import Any

from job_crawler.deadlines import (
    extract_deadline_from_text,
    normalize_deadline,
    parse_datetime_utc,
)
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

_ATOM_NS = "http://www.w3.org/2005/Atom"
_DC_NS = "http://purl.org/dc/elements/1.1/"


def _child_text(element: ET.Element, *tag_names: str) -> str:
    for tag in tag_names:
        node = element.find(tag)
        if node is not None and node.text and node.text.strip():
            return node.text.strip()
    return ""


def _split_title_company(raw_title: str, explicit_company: str) -> tuple[str, str]:
    if explicit_company:
        return raw_title, explicit_company
    if ": " in raw_title:
        company_part, title_part = raw_title.split(": ", 1)
        if len(company_part) <= 60 and title_part:
            return title_part.strip(), company_part.strip()
    if " at " in raw_title:
        title_part, company_part = raw_title.rsplit(" at ", 1)
        if len(company_part) <= 60 and title_part:
            return title_part.strip(), company_part.strip()
    return raw_title, ""


def _format_posted_at(raw_date: str) -> str:
    if not raw_date:
        return ""
    dt = parse_datetime_utc(raw_date)
    if dt is not None:
        return dt.isoformat().replace("+00:00", "Z")
    return raw_date


class RSSJobSource(JobSource):
    """Reusable RSS 2.0 / Atom feed job source for seed URLs."""

    def __init__(
        self,
        *,
        source_name: str,
        feed_url: str,
        default_tags: list[str] | None = None,
        timeout: float = 15.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: HttpClient | None = None,
    ) -> None:
        self._name = source_name
        self.feed_url = feed_url
        self.default_tags = list(default_tags or [])
        self._client = client or HttpClient(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )

    @property
    def name(self) -> str:
        return self._name

    def fetch_jobs(self) -> list[JobListing]:
        xml_text = self._client.get_text(self.feed_url, source_name=self.name)
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            raise SourceFetchError(f"Invalid XML from {self.name}: {exc}") from exc

        # Detect Atom vs RSS 2.0
        if root.tag.endswith("feed"):
            return self._parse_atom(root)
        return self._parse_rss(root)

    def _parse_rss(self, root: ET.Element) -> list[JobListing]:
        channel = root.find("channel")
        items = channel.findall("item") if channel is not None else root.findall(".//item")
        listings: list[JobListing] = []
        for item in items:
            raw_title = _child_text(item, "title")
            link = _child_text(item, "link")
            if not raw_title:
                continue

            guid = _child_text(item, "guid") or link
            if not guid:
                guid = hashlib.sha256(raw_title.encode("utf-8")).hexdigest()[:16]

            explicit_company = _child_text(
                item,
                "company",
                "author",
                f"{{{_DC_NS}}}creator",
            )
            title, company = _split_title_company(raw_title, explicit_company)
            description = _child_text(item, "description", "summary")
            raw_date = _child_text(item, "pubDate", f"{{{_DC_NS}}}date")
            region = _child_text(item, "region", "location") or "Remote"

            tags = list(self.default_tags)
            for cat in item.findall("category"):
                if cat.text and cat.text.strip() and cat.text.strip() not in tags:
                    tags.append(cat.text.strip())

            raw_deadline = _child_text(
                item,
                "deadline",
                "expiration_date",
                "validThrough",
                "expiryDate",
            )
            deadline = normalize_deadline(raw_deadline) or extract_deadline_from_text(
                description
            )

            listings.append(
                JobListing(
                    id=guid,
                    source=self.name,
                    title=title,
                    company=company,
                    location=region,
                    tags=tags,
                    salary=None,
                    description=description,
                    posted_at=_format_posted_at(raw_date),
                    application_deadline=deadline,
                    url=link or guid,
                    apply_url=link or guid,
                )
            )
        return listings

    def _parse_atom(self, root: ET.Element) -> list[JobListing]:
        ns_prefix = f"{{{_ATOM_NS}}}" if root.tag.startswith("{") else ""
        entries = root.findall(f"{ns_prefix}entry")
        listings: list[JobListing] = []

        for entry in entries:
            raw_title = _child_text(entry, f"{ns_prefix}title")
            if not raw_title:
                continue

            link = ""
            for link_el in entry.findall(f"{ns_prefix}link"):
                href = link_el.attrib.get("href", "").strip()
                rel = link_el.attrib.get("rel", "alternate")
                if href and (rel == "alternate" or not link):
                    link = href

            entry_id = _child_text(entry, f"{ns_prefix}id") or link
            if not entry_id:
                entry_id = hashlib.sha256(raw_title.encode("utf-8")).hexdigest()[:16]

            author_el = entry.find(f"{ns_prefix}author")
            explicit_company = ""
            if author_el is not None:
                explicit_company = _child_text(author_el, f"{ns_prefix}name")
            title, company = _split_title_company(raw_title, explicit_company)

            description = _child_text(
                entry,
                f"{ns_prefix}content",
                f"{ns_prefix}summary",
            )
            raw_date = _child_text(
                entry,
                f"{ns_prefix}published",
                f"{ns_prefix}updated",
            )
            tags = list(self.default_tags)
            for cat in entry.findall(f"{ns_prefix}category"):
                term = (cat.attrib.get("term") or cat.text or "").strip()
                if term and term not in tags:
                    tags.append(term)

            deadline = extract_deadline_from_text(description)
            listings.append(
                JobListing(
                    id=entry_id,
                    source=self.name,
                    title=title,
                    company=company,
                    location="Remote",
                    tags=tags,
                    salary=None,
                    description=description,
                    posted_at=_format_posted_at(raw_date),
                    application_deadline=deadline,
                    url=link or entry_id,
                    apply_url=link or entry_id,
                )
            )
        return listings
