# nuxmltvau

Generates [XMLTV](https://github.com/XMLTV/xmltv) guide files for Australian
Freeview (free-to-air) TV, using the same unauthenticated API that powers
<https://freeview.com.au/tv-guide>.

Defaults to Perth (`region_wa_perth`), but any Freeview region code works.

## Usage

```sh
uv run nuxmltvau                     # 7 days of Perth guide -> guide.xml
uv run nuxmltvau --days 2 -o -       # 2 days to stdout
uv run nuxmltvau --region region_nsw_sydney --timezone Australia/Sydney
```

Options:

- `--region` — Freeview region code (default `region_wa_perth`)
- `--days` — days of guide data, 1–14 (default 7; the API holds roughly a week)
- `--timezone` — IANA timezone for programme times (default `Australia/Perth`)
- `--output` / `-o` — output path, `-` for stdout (default `guide.xml`)

## Output

One `<channel>` per broadcast channel (name, LCN, logo) and `<programme>`
entries with title, episode sub-title, synopsis, genres, season/episode
numbers, ACMA classification, artwork, and captioning flags. Output validates
against the official XMLTV DTD and works with Jellyfin, Plex, TVHeadend, etc.

## How it works

The Freeview site is backed by `https://fvau-api-prod.switch.tv/content/v1`:

- `/channels/region/{region}` — channel list for a region
- `/epgs/{dvb_triplet}` — programmes for one channel between `start`/`end`
  (UTC, paginated at 100 rows)

Channels are fetched once, then per-channel EPGs are fetched concurrently and
rendered to XMLTV with times converted to the requested timezone.
