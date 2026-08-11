"""Summary statistics for a generated guide, for publishing alongside it."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, tzinfo
from typing import Any

from .freeview import Channel, Programme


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

    titles = Counter(p.title for p in rows)
    most_title, most_count = titles.most_common(1)[0] if titles else (None, 0)
    horizon = max((p.end for p in rows), default=None)
    return {
        "region": region,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "channels": len(channels),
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
        "most_aired": {"title": most_title, "airings": most_count},
    }
