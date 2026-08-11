"""Generate XMLTV guides for Australian Freeview free-to-air TV."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import replace
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
import typer

from .freeview import DEFAULT_REGION, Channel, FreeviewClient, Programme
from .stats import compute_stats
from .xmltv import assign_channel_ids, build_document, serialize

app = typer.Typer(add_completion=False)


async def _download_logos(
    http: httpx.AsyncClient, channels: list[Channel], logo_dir: Path
) -> dict[str, str]:
    """Download channel logos to logo_dir, mapping dvb_triplet -> filename."""
    logo_dir.mkdir(parents=True, exist_ok=True)
    ids = assign_channel_ids(channels)
    filenames: dict[str, str] = {}

    async def grab(channel: Channel) -> None:
        assert channel.logo_url is not None
        try:
            response = await http.get(channel.logo_url)
            response.raise_for_status()
        except httpx.HTTPError as error:
            typer.echo(
                f"Logo download failed for {channel.channel_name}: {error}", err=True
            )
            return
        slug = ids[channel.dvb_triplet].removesuffix(".freeview.com.au")
        suffix = Path(httpx.URL(channel.logo_url).path).suffix or ".png"
        filename = f"{slug}{suffix}"
        (logo_dir / filename).write_bytes(response.content)
        filenames[channel.dvb_triplet] = filename

    await asyncio.gather(*(grab(channel) for channel in channels if channel.logo_url))
    return filenames


async def _fetch(
    region: str, start: datetime, end: datetime, logo_dir: Path | None
) -> tuple[list[Channel], dict[str, list[Programme]], dict[str, str]]:
    async with httpx.AsyncClient(timeout=30) as http:
        client = FreeviewClient(http)
        channels = await client.get_channels(region)
        if not channels:
            raise typer.BadParameter(f"no channels found for region {region!r}")
        typer.echo(f"Fetched {len(channels)} channels for {region}", err=True)

        triplets = sorted({channel.dvb_triplet for channel in channels})
        results = await asyncio.gather(
            *(client.get_programmes(triplet, start, end) for triplet in triplets)
        )
        logo_files: dict[str, str] = {}
        if logo_dir is not None:
            logo_files = await _download_logos(http, channels, logo_dir)
            typer.echo(f"Downloaded {len(logo_files)} channel logos", err=True)
    programmes = dict(zip(triplets, results))
    total = sum(len(rows) for rows in programmes.values())
    typer.echo(f"Fetched {total} programmes", err=True)
    return channels, programmes, logo_files


@app.command()
def generate(
    region: Annotated[
        str,
        typer.Option(help="Freeview region code, e.g. region_wa_perth."),
    ] = DEFAULT_REGION,
    days: Annotated[
        int,
        typer.Option(min=1, max=14, help="Number of days of guide data to fetch."),
    ] = 7,
    timezone: Annotated[
        str,
        typer.Option(help="IANA timezone for programme times in the output."),
    ] = "Australia/Perth",
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Output file, or - for stdout."),
    ] = Path("guide.xml"),
    logo_dir: Annotated[
        Path | None,
        typer.Option(help="Download channel logos into this directory."),
    ] = None,
    logo_base_url: Annotated[
        str | None,
        typer.Option(
            help="Base URL where the logo directory will be hosted; channel "
            "icons in the XML point here instead of the Freeview image host."
        ),
    ] = None,
    stats_output: Annotated[
        Path | None,
        typer.Option(help="Write guide summary statistics to this JSON file."),
    ] = None,
) -> None:
    """Generate an XMLTV guide from the Freeview Australia EPG."""
    try:
        tz = ZoneInfo(timezone)
    except KeyError:
        raise typer.BadParameter(f"unknown timezone {timezone!r}")
    if (logo_dir is None) != (logo_base_url is None):
        raise typer.BadParameter("--logo-dir and --logo-base-url must be used together")

    start = datetime.combine(datetime.now(tz).date(), time.min, tzinfo=tz)
    end = start + timedelta(days=days)

    channels, programmes, logo_files = asyncio.run(_fetch(region, start, end, logo_dir))
    if logo_base_url is not None:
        base = logo_base_url.rstrip("/")
        channels = [
            replace(channel, logo_url=f"{base}/{logo_files[channel.dvb_triplet]}")
            if channel.dvb_triplet in logo_files
            else channel
            for channel in channels
        ]
    document = serialize(build_document(channels, programmes, tz))

    if str(output) == "-":
        sys.stdout.buffer.write(document)
    else:
        output.write_bytes(document)
        typer.echo(f"Wrote {output}", err=True)

    if stats_output is not None:
        stats = compute_stats(region, channels, programmes, tz)
        stats_output.write_text(json.dumps(stats, indent=2) + "\n")
        typer.echo(f"Wrote {stats_output}", err=True)


@app.command("build-index")
def build_index(
    site_dir: Annotated[
        Path,
        typer.Argument(
            help="Directory holding the generated {city}.xml/.stats.json files."
        ),
    ],
    repo_url: Annotated[
        str,
        typer.Option(help="Repository URL linked from the page."),
    ] = "https://github.com/KyeRussell/nuxmltvau",
) -> None:
    """Render index.html from the per-city stats JSON files in a site directory."""
    from .page import render_index

    output = site_dir / "index.html"
    output.write_text(render_index(site_dir, repo_url))
    typer.echo(f"Wrote {output}", err=True)


def main() -> None:
    app()
