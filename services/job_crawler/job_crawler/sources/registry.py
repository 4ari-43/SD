"""Source registry and diverse seed URL configuration."""

from __future__ import annotations

from dataclasses import dataclass, field

from job_crawler.sources.arbeitnow import ArbeitnowSource
from job_crawler.sources.base import JobSource
from job_crawler.sources.himalayas import HimalayasSource
from job_crawler.sources.http import HttpClient
from job_crawler.sources.jobicy import JobicySource
from job_crawler.sources.remoteok import RemoteOKSource
from job_crawler.sources.remotive import RemotiveSource
from job_crawler.sources.rss import RSSJobSource
from job_crawler.sources.themuse import TheMuseSource
from job_crawler.sources.workingnomads import WorkingNomadsSource


@dataclass(frozen=True)
class RSSSeed:
    """Configuration for a seed RSS/Atom job feed."""

    name: str
    url: str
    default_tags: list[str] = field(default_factory=list)


# Diverse set of free public RSS seed URLs covering multiple remote job categories.
DEFAULT_RSS_SEEDS: tuple[RSSSeed, ...] = (
    RSSSeed(
        name="weworkremotely-all",
        url="https://weworkremotely.com/remote-jobs.rss",
        default_tags=["remote"],
    ),
    RSSSeed(
        name="weworkremotely-programming",
        url="https://weworkremotely.com/categories/remote-programming-jobs.rss",
        default_tags=["programming", "remote"],
    ),
    RSSSeed(
        name="weworkremotely-devops",
        url="https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
        default_tags=["devops", "sysadmin", "remote"],
    ),
    RSSSeed(
        name="weworkremotely-design",
        url="https://weworkremotely.com/categories/remote-design-jobs.rss",
        default_tags=["design", "remote"],
    ),
    RSSSeed(
        name="weworkremotely-product",
        url="https://weworkremotely.com/categories/remote-product-jobs.rss",
        default_tags=["product", "remote"],
    ),
    RSSSeed(
        name="hn-jobs",
        url="https://hnrss.org/jobs",
        default_tags=["hackernews", "tech"],
    ),
)


def build_sources(
    *,
    enabled_names: list[str] | None = None,
    extra_rss_urls: list[str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
    backoff_factor: float = 1.0,
) -> list[JobSource]:
    """Instantiate all configured free API and RSS job sources."""
    client = HttpClient(
        timeout=timeout,
        max_retries=max_retries,
        backoff_factor=backoff_factor,
    )

    all_sources: list[JobSource] = [
        RemoteOKSource(timeout=timeout, max_retries=max_retries, backoff_factor=backoff_factor),
        RemotiveSource(client=client),
        ArbeitnowSource(client=client),
        JobicySource(client=client),
        HimalayasSource(client=client),
        TheMuseSource(client=client),
        WorkingNomadsSource(client=client),
    ]

    for seed in DEFAULT_RSS_SEEDS:
        all_sources.append(
            RSSJobSource(
                source_name=seed.name,
                feed_url=seed.url,
                default_tags=seed.default_tags,
                client=client,
            )
        )

    for idx, url in enumerate(extra_rss_urls or [], start=1):
        cleaned = url.strip()
        if cleaned:
            all_sources.append(
                RSSJobSource(
                    source_name=f"custom-rss-{idx}",
                    feed_url=cleaned,
                    client=client,
                )
            )

    if enabled_names:
        wanted = {name.strip().lower() for name in enabled_names if name.strip()}
        return [src for src in all_sources if src.name.lower() in wanted]

    return all_sources
