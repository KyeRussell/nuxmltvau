"""Generate XMLTV guides for Australian Freeview free-to-air TV."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
import typer

from .freeview import DEFAULT_REGION, Channel, FreeviewClient, Programme
from .xmltv import build_document, serialize

app = typer.Typer(add_completion=False)


async def _fetch(
    region: str, start: datetime, end: datetime
) -> tuple[list[Channel], dict[str, list[Programme]]]:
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
    programmes = dict(zip(triplets, results))
    total = sum(len(rows) for rows in programmes.values())
    typer.echo(f"Fetched {total} programmes", err=True)
    return channels, programmes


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
) -> None:
    """Generate an XMLTV guide from the Freeview Australia EPG."""
    try:
        tz = ZoneInfo(timezone)
    except KeyError:
        raise typer.BadParameter(f"unknown timezone {timezone!r}")

    start = datetime.combine(datetime.now(tz).date(), time.min, tzinfo=tz)
    end = start + timedelta(days=days)

    channels, programmes = asyncio.run(_fetch(region, start, end))
    document = serialize(build_document(channels, programmes, tz))

    if str(output) == "-":
        sys.stdout.buffer.write(document)
    else:
        output.write_bytes(document)
        typer.echo(f"Wrote {output}", err=True)


def main() -> None:
    app()
