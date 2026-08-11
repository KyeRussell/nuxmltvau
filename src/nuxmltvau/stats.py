"""Summary statistics for a generated guide, for publishing alongside it."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, tzinfo
from typing import Any

from .freeview import Channel, Programme

# Share of a channel's airings above which its top title counts as loop
# filler (dedicated shopping/racing channels and the like).
_FILLER_CHANNEL_SHARE = 0.3
# Share of a title's airings starting between midnight and 6am above which
# it counts as overnight filler (shopping blocks, slow-TV loops).
_FILLER_OVERNIGHT_SHARE = 0.5
# How many most-aired titles to report.
_TOP_AIRED = 10


def _most_aired(programmes: dict[str, list[Programme]], tz: tzinfo) -> dict[str, Any]:
    """The most-aired titles, skipping filler.

    Home shopping, infomercials and loop programming air so often that the
    top slot would permanently be theirs. A title is filler if it mentions
    shopping, fills an outsized share of one channel's schedule, airs mostly
    overnight, or is an unclassified (NC) Lifestyle programme — Freeview's
    fingerprint for infomercials (news and sport are also unclassified, but
    under their own genres). Skipped titles that outranked the winner are
    reported.

    Concurrent airings of a title count once, so simulcasts (HD variants,
    regional repeats of the same feed) don't inflate the tally.
    """
    rows = [p for plist in programmes.values() for p in plist]
    airings = {(p.title, p.start) for p in rows}
    counts = Counter(title for title, _ in airings)
    overnight = Counter(
        title for title, start in airings if start.astimezone(tz).hour < 6
    )
    nc_lifestyle = {
        p.title for p in rows if p.classification == "NC" and "Lifestyle" in p.genres
    }
    channel_dominant: set[str] = set()
    for plist in programmes.values():
        if not plist:
            continue
        title, count = Counter(p.title for p in plist).most_common(1)[0]
        if count / len(plist) > _FILLER_CHANNEL_SHARE:
            channel_dominant.add(title)

    def is_filler(title: str) -> bool:
        return (
            "shopping" in title.lower()
            or title in channel_dominant
            or title in nc_lifestyle
            or overnight[title] / counts[title] > _FILLER_OVERNIGHT_SHARE
        )

    top: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for title, count in counts.most_common():
        if is_filler(title):
            if not top:
                excluded.append({"title": title, "airings": count})
        else:
            top.append({"title": title, "airings": count})
            if len(top) == _TOP_AIRED:
                break
    return {"top": top, "excluded": excluded}


def compute_stats(
    region: str,
    channels: list[Channel],
    programmes: dict[str, list[Programme]],
    tz: tzinfo,
) -> dict[str, Any]:
    rows = [p for plist in programmes.values() for p in plist]
    total = len(rows)

    def pct(count: int) -> float:
        return round(100 * count / total, 1) if total else 0.0

    horizon = max((p.end for p in rows), default=None)
    return {
        "region": region,
        "timezone": getattr(tz, "key", str(tz)),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "channels": len(channels),
        "channel_list": [{"name": c.channel_name, "lcn": c.lcn} for c in channels],
        "programmes": total,
        "data_until": (
            horizon.astimezone(tz).isoformat(timespec="minutes") if horizon else None
        ),
        "coverage_pct": {
            "synopsis": pct(sum(1 for p in rows if p.synopsis)),
            "episode_numbers": pct(sum(1 for p in rows if p.episode_number)),
            "artwork": pct(sum(1 for p in rows if p.image_url or p.show_image_url)),
            "classification": pct(sum(1 for p in rows if p.classification)),
        },
        "total_hours": round(
            sum((p.end - p.start).total_seconds() for p in rows) / 3600
        ),
        "movies": sum(1 for p in rows if p.is_movie),
        "most_aired": _most_aired(programmes, tz),
    }
