"""Render channels and programmes as an XMLTV document."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, tzinfo
from xml.etree import ElementTree as ET

from .freeview import Channel, Programme

GENERATOR_NAME = "nuxmltvau"
SOURCE_URL = "https://freeview.com.au/tv-guide"


def _slug(channel: Channel) -> str:
    return re.sub(r"[^a-z0-9]+", "-", channel.channel_code.lower()).strip("-")


def assign_channel_ids(channels: list[Channel]) -> dict[str, str]:
    """Map each channel's dvb_triplet to a unique XMLTV channel id.

    Some channels share a channel_code (e.g. simulcasts of Seven on LCNs 7,
    70 and 71), so colliding slugs get their LCN appended.
    """
    slug_counts = Counter(_slug(channel) for channel in channels)
    ids: dict[str, str] = {}
    for channel in channels:
        slug = _slug(channel)
        if slug_counts[slug] > 1:
            slug = f"{slug}-{channel.lcn}"
        ids[channel.dvb_triplet] = f"{slug}.freeview.com.au"
    return ids


def _format_time(value: datetime, tz: tzinfo) -> str:
    return value.astimezone(tz).strftime("%Y%m%d%H%M%S %z")


# Extra category names recognised by guide software (notably Channels DVR,
# which drives its Kids/News/Sports filters and movie handling off these).
_CATEGORY_ALIASES = {
    "news & current affairs": "News",
    "sport": "Sports",
    "children's": "Children",
}


def _categories(programme: Programme) -> list[str]:
    names: list[str] = []
    for genre in (*programme.genres, *programme.subgenres):
        if genre not in names:
            names.append(genre)
    for genre in programme.genres:
        alias = _CATEGORY_ALIASES.get(genre.lower())
        if alias and alias not in names:
            names.append(alias)
    if programme.is_movie and "Movie" not in names:
        names.append("Movie")
    return names


def _date(programme: Programme) -> str | None:
    """Programme date per the spec: year of release for films, otherwise the
    original air date, at whatever precision the API provided."""
    if programme.is_movie and programme.year:
        return programme.year
    if programme.air_date:
        return programme.air_date.replace("-", "")
    if programme.season_number and re.fullmatch(
        r"(19|20)\d\d", programme.season_number
    ):
        return programme.season_number
    return None


def _episode_numbers(programme: Programme) -> list[tuple[str, str]]:
    """(system, value) pairs for <episode-num> elements.

    Channels DVR needs a unique identifier per episode to index and record
    airings, so alongside the standard numbering systems we emit the
    Freeview CRID (or episode UUID) under a "freeview" system.
    """
    numbers: list[tuple[str, str]] = []
    episode = programme.episode_number
    season = programme.season_number or ""
    if episode and episode.isdigit():
        season_part = str(int(season) - 1) if season.isdigit() else ""
        numbers.append(("xmltv_ns", f"{season_part}.{int(episode) - 1}."))
        if season.isdigit():
            onscreen = f"S{int(season):02d}E{int(episode):02d}"
            numbers.append(("onscreen", onscreen))
            numbers.append(("SxxExx", onscreen))
    if programme.episode_uid:
        numbers.append(("freeview", programme.episode_uid))
    return numbers


def _programme_element(
    programme: Programme, channel_ref: str, tz: tzinfo, hd: bool
) -> ET.Element:
    element = ET.Element(
        "programme",
        start=_format_time(programme.start, tz),
        stop=_format_time(programme.end, tz),
        channel=channel_ref,
    )
    ET.SubElement(element, "title", lang="en").text = programme.title
    if programme.episode_title:
        ET.SubElement(element, "sub-title", lang="en").text = programme.episode_title
    if programme.synopsis:
        ET.SubElement(element, "desc", lang="en").text = programme.synopsis
    if date := _date(programme):
        ET.SubElement(element, "date").text = date
    for category in _categories(programme):
        ET.SubElement(element, "category", lang="en").text = category
    minutes = int((programme.end - programme.start).total_seconds() // 60)
    if minutes > 0:
        ET.SubElement(element, "length", units="minutes").text = str(minutes)
    if programme.image_url:
        ET.SubElement(element, "icon", src=programme.image_url)
    if programme.catchup_url:
        ET.SubElement(element, "url").text = programme.catchup_url
    for system, value in _episode_numbers(programme):
        ET.SubElement(element, "episode-num", system=system).text = value
    if programme.air_date:
        ET.SubElement(
            element, "episode-num", system="original-air-date"
        ).text = programme.air_date
    if programme.series_id:
        ET.SubElement(
            element, "series-id", system="freeview"
        ).text = programme.series_id
    if hd:
        video = ET.SubElement(element, "video")
        ET.SubElement(video, "quality").text = "HDTV"
    if programme.captioned:
        ET.SubElement(element, "subtitles", type="teletext")
    if programme.classification:
        rating = ET.SubElement(element, "rating", system="ACMA")
        ET.SubElement(rating, "value").text = programme.classification
    if programme.show_image_url and programme.show_image_url != programme.image_url:
        ET.SubElement(element, "image", type="poster").text = programme.show_image_url
    return element


def build_document(
    channels: list[Channel],
    programmes: dict[str, list[Programme]],
    tz: tzinfo,
) -> ET.Element:
    """Build the <tv> element.

    `programmes` maps each channel's dvb_triplet to its programme list.
    """
    tv = ET.Element(
        "tv",
        attrib={
            "source-info-url": SOURCE_URL,
            "source-info-name": "Freeview Australia",
            "generator-info-name": GENERATOR_NAME,
        },
    )
    ids = assign_channel_ids(channels)
    for channel in channels:
        element = ET.SubElement(tv, "channel", id=ids[channel.dvb_triplet])
        ET.SubElement(element, "display-name", lang="en").text = channel.channel_name
        if channel.lcn is not None:
            ET.SubElement(element, "display-name").text = str(channel.lcn)
            ET.SubElement(element, "lcn").text = str(channel.lcn)
        if channel.logo_url:
            ET.SubElement(element, "icon", src=channel.logo_url)
    for channel in channels:
        ref = ids[channel.dvb_triplet]
        hd = "HD" in channel.channel_name.upper()
        for programme in programmes.get(channel.dvb_triplet, []):
            tv.append(_programme_element(programme, ref, tz, hd))
    return tv


def serialize(tv: ET.Element) -> bytes:
    ET.indent(tv)
    body = ET.tostring(tv, encoding="unicode")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE tv SYSTEM "xmltv.dtd">\n'
        f"{body}\n"
    ).encode()
