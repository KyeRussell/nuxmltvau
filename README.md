# nuxmltvau

Generates [XMLTV](https://github.com/XMLTV/xmltv) guide files for Australian
Freeview (free-to-air) TV, using the same unauthenticated API that powers
<https://freeview.com.au/tv-guide>.

Defaults to Perth (`region_wa_perth`), but any Freeview region code works.

## Usage

```sh
uv run nuxmltvau generate                     # 7 days of Perth guide -> guide.xml
uv run nuxmltvau generate --days 2 -o -       # 2 days to stdout
uv run nuxmltvau generate --region region_nsw_sydney --timezone Australia/Sydney
uv run nuxmltvau build-index site/            # render index.html from stats files
```

Options:

- `--region` — Freeview region code (default `region_wa_perth`)
- `--days` — days of guide data, 1–14 (default 7; the API holds roughly a week)
- `--timezone` — IANA timezone for programme times (default `Australia/Perth`)
- `--output` / `-o` — output path, `-` for stdout (default `guide.xml`)
- `--stats-output` — also write guide summary statistics (counts, data
  horizon, metadata coverage) to this JSON file

`build-index` renders the published index page (per-city stats sections and
a channel availability matrix) from the `{city}.stats.json` files in a
directory, using the Jinja template in `src/nuxmltvau/templates/`.

## Output

One `<channel>` per broadcast channel (name, LCN, logo) and `<programme>`
entries with title, episode sub-title, synopsis, genres and subgenres,
season/episode numbers, original air date, release year and length, ACMA
classification, artwork (episode still plus show poster), HD flag,
captioning flags, and iview/broadcaster catch-up URLs where available.

Two non-standard elements are included for guide software compatibility:
`<lcn>` and `<series-id>`/`<episode-num system="freeview">` (unique
identifiers Channels DVR uses to group and record airings). Everything else
validates against the official XMLTV DTD, and the output works with
Channels DVR, Jellyfin, Plex, TVHeadend, etc.

## How it works

The Freeview site is backed by `https://fvau-api-prod.switch.tv/content/v1`:

- `/channels/region/{region}` — channel list for a region
- `/epgs/{dvb_triplet}` — programmes for one channel between `start`/`end`
  (UTC, paginated at 100 rows)

Channels are fetched once, then per-channel EPGs are fetched concurrently and
rendered to XMLTV with times converted to the requested timezone.
