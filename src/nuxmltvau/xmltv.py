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


def _episode_num_xmltv_ns(programme: Programme) -> str | None:
    episode = programme.episode_number
    if not episode or not episode.isdigit():
        return None
    episode_index = int(episode) - 1
    season = programme.season_number or ""
    season_part = str(int(season) - 1) if season.isdigit() else ""
    return f"{season_part}.{episode_index}."


def _programme_element(
    programme: Programme, channel_ref: str, tz: tzinfo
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
    if programme.season_number and re.fullmatch(
        r"(19|20)\d\d", programme.season_number
    ):
        ET.SubElement(element, "date").text = programme.season_number
    for genre in programme.genres:
        ET.SubElement(element, "category", lang="en").text = genre
    if programme.image_url:
        ET.SubElement(element, "icon", src=programme.image_url)
    if xmltv_ns := _episode_num_xmltv_ns(programme):
        ET.SubElement(element, "episode-num", system="xmltv_ns").text = xmltv_ns
    if programme.captioned:
        ET.SubElement(element, "subtitles", type="teletext")
    if programme.classification:
        rating = ET.SubElement(element, "rating", system="ACMA")
        ET.SubElement(rating, "value").text = programme.classification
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
        if channel.logo_url:
            ET.SubElement(element, "icon", src=channel.logo_url)
    for channel in channels:
        ref = ids[channel.dvb_triplet]
        for programme in programmes.get(channel.dvb_triplet, []):
            tv.append(_programme_element(programme, ref, tz))
    return tv


def serialize(tv: ET.Element) -> bytes:
    ET.indent(tv)
    body = ET.tostring(tv, encoding="unicode")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE tv SYSTEM "xmltv.dtd">\n'
        f"{body}\n"
    ).encode()
