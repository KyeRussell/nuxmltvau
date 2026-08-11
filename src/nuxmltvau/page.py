"""Render the published index page from per-city stats files."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader


def _mb(path: Path) -> str:
    return f"{path.stat().st_size / 1e6:.1f} MB" if path.exists() else "?"


def _load_cities(site_dir: Path) -> list[dict[str, Any]]:
    cities = []
    for stats_path in sorted(site_dir.glob("*.stats.json")):
        slug = stats_path.name.removesuffix(".stats.json")
        stats = json.loads(stats_path.read_text())
        until = (
            datetime.fromisoformat(stats["data_until"]) if stats["data_until"] else None
        )
        updated = datetime.fromisoformat(stats["generated_at"])
        cities.append(
            {
                "slug": slug,
                "name": slug.capitalize(),
                "stats": stats,
                "xml_size": _mb(site_dir / f"{slug}.xml"),
                "gz_size": _mb(site_dir / f"{slug}.xml.gz"),
                "data_until": until.strftime("%a %d %b %H:%M") if until else "?",
                "updated": updated.strftime("%H:%M UTC"),
            }
        )
    return cities


def _channel_matrix(cities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Channel-name rows with one cell per city listing its LCN(s) there."""
    lcns_by_channel: dict[str, dict[str, list[int | None]]] = {}
    for city in cities:
        for channel in city["stats"]["channel_list"]:
            lcns_by_channel.setdefault(channel["name"], {}).setdefault(
                city["slug"], []
            ).append(channel["lcn"])

    def sort_key(item: tuple[str, dict[str, list[int | None]]]) -> tuple[int, str]:
        name, per_city = item
        lcns = [lcn for lcns in per_city.values() for lcn in lcns if lcn is not None]
        return (min(lcns) if lcns else 10_000, name.lower())

    rows = []
    for name, per_city in sorted(lcns_by_channel.items(), key=sort_key):
        cells = []
        for city in cities:
            lcns = per_city.get(city["slug"])
            if lcns is None:
                cells.append("")
            else:
                numbered = sorted({lcn for lcn in lcns if lcn is not None})
                cells.append(
                    ", ".join(str(lcn) for lcn in numbered) or "\N{CHECK MARK}"
                )
        rows.append({"name": name, "cells": cells})
    return rows


def render_index(site_dir: Path, repo_url: str) -> str:
    env = Environment(
        loader=PackageLoader("nuxmltvau"),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    cities = _load_cities(site_dir)
    return env.get_template("index.html.j2").render(
        cities=cities,
        matrix=_channel_matrix(cities),
        repo_url=repo_url,
        updated=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
    )
