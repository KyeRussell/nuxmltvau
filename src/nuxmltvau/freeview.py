"""Client for the Freeview Australia content API (fvau-api-prod.switch.tv)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

API_BASE = "https://fvau-api-prod.switch.tv/content/v1"
DEFAULT_REGION = "region_wa_perth"
PAGE_LIMIT = 100  # the API rejects larger values with a 400
CONCURRENCY = 8
RETRIES = 3


@dataclass(frozen=True)
class Channel:
    channel_code: str
    channel_name: str
    lcn: int | None
    dvb_triplet: str
    logo_url: str | None


@dataclass(frozen=True)
class Programme:
    start: datetime
    end: datetime
    title: str
    episode_title: str | None
    synopsis: str | None
    episode_number: str | None
    season_number: str | None
    genres: tuple[str, ...] = ()
    subgenres: tuple[str, ...] = ()
    classification: str | None = None
    image_url: str | None = None
    show_image_url: str | None = None
    captioned: bool = False
    content_type: str | None = None
    progtype: str | None = None
    series_id: str | None = None
    episode_uid: str | None = None
    air_date: str | None = None
    year: str | None = None
    catchup_url: str | None = None

    @property
    def is_movie(self) -> bool:
        return self.content_type == "movie" or self.progtype in (
            "feature-film",
            "tv-movie",
        )


def _category_values(categories: list[str], prefix: str) -> list[str]:
    return [c.removeprefix(prefix) for c in categories if c.startswith(prefix)]


def _https(url: str | None) -> str | None:
    """Upgrade http:// image URLs; the API returns them despite HTTPS support."""
    if url and url.startswith("http://"):
        return "https://" + url.removeprefix("http://")
    return url


def _first_image_url(entity: dict[str, Any]) -> str | None:
    images = entity.get("related", {}).get("images") or []
    return _https(images[0].get("url")) if images else None


def _parse_channel(row: dict[str, Any]) -> Channel:
    logo_url = None
    for image in row.get("related", {}).get("images") or []:
        logo_url = image.get("url")
        if "channel-logo-light-bg" in image.get("tags", []):
            break
    return Channel(
        channel_code=row["channel_code"],
        channel_name=row.get("channel_name") or row["channel_code"],
        lcn=row.get("lcn"),
        dvb_triplet=row["dvb_triplet"],
        logo_url=_https(logo_url),
    )


def _parse_programme(row: dict[str, Any]) -> Programme:
    related = row.get("related") or {}
    episodes = related.get("episodes") or []
    shows = related.get("shows") or []
    episode = episodes[0] if episodes else {}
    show = shows[0] if shows else {}
    categories = episode.get("categories") or show.get("categories") or []

    title = row.get("title") or show.get("title") or episode.get("title") or "Unknown"
    episode_title = episode.get("title")
    if episode_title == title:
        episode_title = None

    seasons = _category_values(categories, "season_number/")
    classifications = _category_values(categories, "classification/")
    content_types = _category_values(categories, "content_type/")
    crids = _category_values(categories, "crid_value/")
    progtypes = [
        t.removeprefix("onapi-progtype:")
        for t in episode.get("tags") or []
        if t.startswith("onapi-progtype:")
    ]
    attributes = episode.get("attributes") or {}
    catchup_url = None
    for entry in attributes.get("urls") or []:
        if isinstance(entry, dict) and entry.get("type") == "web" and entry.get("url"):
            catchup_url = entry["url"]
            break

    return Programme(
        start=datetime.fromisoformat(row["start"]),
        end=datetime.fromisoformat(row["end"]),
        title=title,
        episode_title=episode_title,
        synopsis=episode.get("synopsis") or show.get("synopsis"),
        episode_number=episode.get("episode_number"),
        season_number=seasons[0] if seasons else None,
        genres=tuple(_category_values(categories, "genres/")),
        subgenres=tuple(_category_values(categories, "subgenres/")),
        classification=classifications[0] if classifications else None,
        image_url=_first_image_url(episode) or _first_image_url(show),
        show_image_url=_first_image_url(show),
        captioned="captioned" in (row.get("tags") or []),
        content_type=content_types[0] if content_types else None,
        progtype=progtypes[0] if progtypes else None,
        series_id=show.get("show_id") or episode.get("episode_id"),
        episode_uid=crids[0] if crids else episode.get("id"),
        air_date=attributes.get("air_date"),
        year=str(attributes["year"]) if attributes.get("year") else None,
        catchup_url=catchup_url,
    )


@dataclass
class FreeviewClient:
    http: httpx.AsyncClient
    _semaphore: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(CONCURRENCY)
    )

    async def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(RETRIES):
            try:
                response = await self.http.get(f"{API_BASE}{path}", params=params)
                response.raise_for_status()
                return response.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as error:
                if (
                    isinstance(error, httpx.HTTPStatusError)
                    and error.response.status_code < 500
                    and error.response.status_code != 429
                ):
                    raise
                last_error = error
                await asyncio.sleep(2**attempt)
        raise last_error  # type: ignore[misc]

    async def _get_paginated(
        self, path: str, params: dict[str, Any]
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = await self._get_json(
                path, {**params, "limit": PAGE_LIMIT, "offset": offset}
            )
            rows.extend(page.get("data") or [])
            pagination = page.get("meta", {}).get("pagination", {})
            if not pagination.get("more"):
                return rows
            offset += PAGE_LIMIT

    async def get_channels(self, region: str = DEFAULT_REGION) -> list[Channel]:
        rows = await self._get_paginated(
            f"/channels/region/{region}",
            {
                "include_related": 1,
                "expand_related": "full",
                "related_entity_types": "images",
                "platform": "mobile_web",
            },
        )
        channels = [_parse_channel(row) for row in rows if row.get("dvb_triplet")]
        return sorted(channels, key=lambda c: (c.lcn is None, c.lcn))

    async def get_programmes(
        self, dvb_triplet: str, start: datetime, end: datetime
    ) -> list[Programme]:
        async with self._semaphore:
            rows = await self._get_paginated(
                f"/epgs/{dvb_triplet}",
                {
                    "start": start.isoformat().replace("+00:00", "Z"),
                    "end": end.isoformat().replace("+00:00", "Z"),
                    "sort": "start",
                    "related_entity_types": "episode.firstImage,shows.firstImage",
                    "related_levels": 2,
                    "include_related": 1,
                    "expand_related": "full",
                },
            )
        return [_parse_programme(row) for row in rows]
