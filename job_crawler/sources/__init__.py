"""Job source registry and exports."""

from job_crawler.sources.arbeitnow import ArbeitnowSource
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.himalayas import HimalayasSource
from job_crawler.sources.jobicy import JobicySource
from job_crawler.sources.registry import DEFAULT_RSS_SEEDS, RSSSeed, build_sources
from job_crawler.sources.remoteok import RemoteOKSource
from job_crawler.sources.remotive import RemotiveSource
from job_crawler.sources.rss import RSSJobSource
from job_crawler.sources.themuse import TheMuseSource
from job_crawler.sources.workingnomads import WorkingNomadsSource

__all__ = [
    "ArbeitnowSource",
    "DEFAULT_RSS_SEEDS",
    "HimalayasSource",
    "JobSource",
    "JobicySource",
    "RSSJobSource",
    "RSSSeed",
    "RemoteOKSource",
    "RemotiveSource",
    "SourceFetchError",
    "TheMuseSource",
    "WorkingNomadsSource",
    "build_sources",
]
