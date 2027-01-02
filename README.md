# tper: TPER public transport from the command line

[![CI](https://github.com/rolench/tper-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/rolench/tper-cli/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tper-cli?label=PyPI&cacheSeconds=3600)](https://pypi.org/project/tper-cli/)
[![CodeQL](https://github.com/rolench/tper-cli/actions/workflows/codeql.yml/badge.svg)](https://github.com/rolench/tper-cli/actions/workflows/codeql.yml)
[![Upstream](https://github.com/rolench/tper-cli/actions/workflows/upstream.yml/badge.svg)](https://github.com/rolench/tper-cli/actions/workflows/upstream.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

`tper` is a command-line interface for the public transport of **Bologna and Ferrara** run by [TPER](https://www.tper.it/) (Trasporto Passeggeri Emilia-Romagna). It is meant for **AI agents** (Claude Code, Gemini CLI, Codex, scripts) and for people who want a bus time, a train delay, a fare or a piece of news without opening an app. You can see when the next bus arrives, follow a train and its delay, find stops and lines, work out how many fare zones a trip crosses, compare tickets and passes, read service news, check rail disruptions and send a complaint. Output is predictable JSON, and complaints go through safety rails.

It speaks only to **official public sources**: the Hello Bus web service, TPER's open data, its RSS feeds, its zone calculator and complaint form, and RFI's live station boards. No account and no API key are needed.

> **Unofficial.** Not affiliated with or endorsed by TPER, RFI or Trenitalia. TPER and its logo are trademarks of their owners.

The output below only shows the format: trains, times and prices are invented.

```console
$ tper bus arrivals 4476
LINE  TYPE      TIME   IN MIN  BUS   WHEELCHAIR
11B   realtime  10:08  8       9001  yes
11B   realtime  10:20  20      9002  yes

$ tper rail board "bologna centrale" --carrier tper -n 4
TRAIN  CATEGORY  CARRIER          TO/FROM        TIME   DELAY  PLAT.    STATUS
70001  REG       TRENITALIA TPER  EXAMPLE TOWN   10:10  20     1        delayed
70002  REG       TRENITALIA TPER  SAMPLE CITY    10:20  0      2        onTime
...

$ tper -f json rail train 70001
{"found":true,"train":"70001","carrier":"TRENITALIA TPER","destination":"EXAMPLE TOWN","time":"10:10","expectedTime":"10:30","delayMinutes":20,"status":"delayed","platform":"1","stops":[{"station":"SAMPLE STOP","time":"10:15"},...],"station":"Bologna Centrale","board":"departures"}

$ tper fare quote --from Bologna --to "San Giovanni in Persiceto" --profile under27
3 zone(s), bologna price list, profile under27
KIND            NAME                                            ZONES  PROFILE   PRICE €  PER RIDE
single          Single ticket                                   3      ordinary  3.0
single_onboard  Single ticket bought on board (coins / driver)  3      ordinary  4.0
carnet10        10-ride carnet                                  3      ordinary  25.0     2.5
monthly         Monthly pass (personal)                         3      under27   40.0
annual          Annual pass (personal)                          3      under27   360.0

$ tper fare compare --urban bologna --days-per-week 5 --profile under27
cheapest: Annual pass (personal) at 20.00 EUR/month
OPTION                       PROFILE   € / MONTH  HOW
Annual pass (personal)       under27   20.0       240.00 / 12 months
Annual pass (transferable)   ordinary  25.0       300.00 / 12 months
Monthly pass (transferable)  under27   30.0       flat monthly price
...

$ tper -f json bus arrivals 4476 -l 11
{"arrivals":[{"line":"11B","type":"realtime","time":"10:08","bus":"9001","wheelchair":true,"minutes":8}],"stop":"4476","stopName":"LAPIDARI","mode":"realtime","fetchedAt":"2026-01-01T10:00:00+01:00","source":"TPER Hello Bus"}
```

## Features

- **Live buses.** Real-time arrivals from TPER's own GPS data (`tper bus arrivals`), or the timetable for a given time with `--at 18:30`. Stops by code **or by name**: a name that matches several stops is answered with the candidates instead of a guess.
- **Trains.** `tper rail board STATION` shows the live departures or arrivals of a station with delay, platform and carrier (Trenitalia Tper, Trenitalia, Italo…), and `tper rail train NUMBER` follows one train: expected time, platform and next stops. Data comes from RFI's live station boards.
- **Stops and lines.** Search stops with accent- and typo-tolerant matching, find the stops near a point, see which lines serve a stop and the nearest ticket retailer.
- **Fares you can trust.** The number of zones of a trip comes from TPER's own zone calculator; prices come from the official price list (Bologna, Ferrara and Imola urban networks, extra-urban zones 1 to 10, Ferrobus). Reduced prices for under 27, over 65 and over 70.
- **Which ticket is cheapest.** `tper fare compare` weighs single tickets, carnets, day tickets, monthly and annual passes against how much you travel, and tells you the break-even point.
- **News.** TPER's RSS feeds (Bologna, Ferrara, rail, Corrente, parking) merged, filterable by line and date. For railway works and disruptions see Trenitalia's [Notizie Infomobilità](https://www.trenitalia.com/it/informazioni/Infomobilita/notizie-infomobilita.app.html): its terms do not let a program read that page for you.
- **Rail reference data.** The FER railway lines and stations with their fare zones.
- **Complaints.** Store your details once, then file a *reclamo* through TPER's own web form from the terminal, with a preview, a confirmation step and duplicate protection (experimental).
- **Agent-friendly:**
  - JSON when piped
  - `--fields` to trim output
  - stable exit codes
  - JSON errors with hints
  - `tper schema` introspection
  - a ready-made [agent skill](skills/tper/SKILL.md) and a Claude Code plugin

## Install

Requires Python 3.11+. The only dependencies are `click`, `requests` and `defusedxml`.

```bash
pipx install tper-cli          # or: uv tool install tper-cli
# development version:
pipx install git+https://github.com/rolench/tper-cli
tper doctor                                                # checks every online service the CLI uses
```

The first command that needs the open data downloads it (about 3 MB) into the cache; `tper data update` refreshes it. Nothing else to set up. `tper config init` writes an optional config file, and complaints need your details once (`tper claim profile init`).

## Commands

| Command | What it does |
|---|---|
| `tper bus arrivals STOP [-l LINE] [--at HH:MM]` | Next buses at a stop (code or name): live, or timetable with `--at` |
| `tper bus stops search QUERY [-m CITY]` / `near LAT LON [-r M]` / `get STOP [--retailer]` | Find stops, see lines and fare zone |
| `tper bus lines [-q PREFIX]` / `bus line LINE [--city CITY]` | Lines, and the stops and fare zones of a line. When two cities share the number (11 is in Bologna and Ferrara) you get both, and `--city` keeps one |
| `tper rail board STATION [--arrivals] [-c CARRIER]` | Live departures/arrivals of a station: delay, platform, carrier |
| `tper rail train NUMBER [-s STATION]…` | Follow a train: delay, platform, next stops |
| `tper rail lines` / `rail stations [-q TEXT] [--rfi]` | FER railway lines and stations (open data), or RFI board names |
| `tper news [-c CATEGORY] [-l LINE] [--since DATE] [--full]` | TPER news and diversions |
| `tper zones list [--city CITY] [--all]` / `zones get ZONE` | Fare zones of a city, and the localities, stops and lines of one (by code, name or locality) |
| `tper fare places QUERY [--localities]` | Place names the zone calculator understands |
| `tper fare zones FROM TO` | Number of fare zones of a trip, or the urban network when an urban ticket is enough |
| `tper fare quote (--from A --to B \| --zones N \| --urban CITY) [-p PROFILE]` | Every ticket and pass that fits, with prices |
| `tper fare compare … [--days-per-week D] [--rides-per-day R]` | Cheapest way to pay for your usage |
| `tper fare list [--area …] [--kind …]` | The whole price list |
| `tper claim profile init\|show\|path\|delete` | Your complaint details, stored locally |
| `tper claim file …` / `claim history` / `claim check` | Send a complaint, see what was sent, check the form |
| `tper data status\|update\|clear` | The cached open data |
| `tper doctor [--offline]` | Check every service the CLI depends on |
| `tper mcp [--list-tools] [--http]` | Run as an [MCP server](#mcp-server), local or [remote](#remote-server) |
| `tper config show\|init` / `tper schema [COMMAND]` | Configuration, and every command as JSON |

Run `tper COMMAND --help` for every option. Global options (`-f`, `--fields`, `--debug`) go **before** the command: `tper -f table bus arrivals 4476`.

## Output and exit codes

- stdout carries only data. On a terminal you get tables; when piped you get JSON. Force a format with `-f json|ndjson|table` before the command or `TPER_FORMAT`.
- `--fields line,time` trims the output; dotted paths work.
- Errors are a single JSON object on stderr, for example `{"error": {"exitCode": 3, "reason": "ambiguous", "message": "'stazione centrale' matches 14 stops: pick one by code", "hint": "…", "candidates": [...]}}`.

| Exit code | Meaning |
|---|---|
| 0 | Success (including "no more buses today", reported in `message`) |
| 1 | A TPER/RFI service or the network failed |
| 2 | Local setup needed: open data not downloadable, no complaint profile |
| 3 | Invalid input (bad stop, time, line, place, ambiguous name) |
| 4 | Blocked by local policy, duplicate complaint, or confirmation (`--yes`) missing |
| 5 | Internal error (please report it) |

## Where the data comes from

| Data | Source | Terms |
|---|---|---|
| Live and scheduled bus arrivals | [Hello Bus web service](https://hellobuswsweb.tper.it/web-services/hellobus.asmx), published by TPER | No login or key; it is on a tper.it subdomain, so TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) apply: personal use, no redistribution |
| Stops, lines, zones, retailers, rail stations | [TPER open data](https://solweb.tper.it/web/tools/open-data/open-data.aspx) | CC BY 3.0 IT, **Dati: Tper S.p.A.** |
| Prices | [tper.it/biglietti-abbonamenti/tariffe](https://www.tper.it/biglietti-abbonamenti/tariffe), read on your computer and cached for a week | TPER's [terms](https://www.tper.it/content/termini-di-utilizzo): personal use, no redistribution. No price ships with this package |
| Kinds of zone, urban areas | [tper.it/mi-muovo/zone](https://www.tper.it/mi-muovo/zone), the zone codes are in `areas.py` | A few codes, stated as facts; TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) |
| Zone counts | TPER's public [zone calculator](https://solweb.tper.it/web/tools/zone-calculator.aspx) | TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) |
| News | TPER's [RSS feeds](https://www.tper.it/content/feed-rss) | TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) |
| Live train boards | RFI's [monitor arrivi e partenze live](https://www.rfi.it/it/stazioni.html) (station pages on rfi.it, boards on `iechub.rfi.it`) | Public pages, no `robots.txt`; RFI's [terms](https://www.rfi.it/it/misc/termini-e-condizioni.html) allow personal, non-commercial use and forbid redistribution without consent |
| Complaints | TPER's [complaint form](https://solweb.tper.it/web/communications/complaints.aspx) | Your own data, sent by you; TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) |

The Apache-2.0 license covers this code only, not the content of these sources: using the tool for yourself is one thing, republishing its output is another, and only the open data allow it.

Output derived from the open data carries a `source` field with the attribution the licence asks for.

### What this project leaves out, and why

`tper` is for personal, non-commercial use. We read the terms of use of every source (last checked on 2 January 2027) and made these choices:

| Choice | Reason |
|---|---|
| No price list in the package or in this repository. Your computer reads it from tper.it and keeps it for a week | TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) allow downloading for personal or informational use, and forbid publishing, reworking and distributing the content of its sites. Shipping the prices would be distributing them |
| No saved page of TPER or RFI in the tests, and invented trains, times and prices in the examples | Same rule, and RFI's [terms](https://www.rfi.it/it/misc/termini-e-condizioni.html) forbid reproducing and publishing its content without consent |
| No command for Trenitalia's rail notices, only a [link](https://www.trenitalia.com/it/informazioni/Infomobilita/notizie-infomobilita.app.html) | Trenitalia's [terms](https://www.trenitalia.com/it/informazioni/termini-e-condizioni-di-utilizzo-sito-trenitalia.html) forbid any use not expressly allowed, including downloading the content and using it in another computer environment |
| Stops, lines, stations and zones are used freely, with attribution | They are [open data](https://solweb.tper.it/web/tools/open-data/open-data-legal.aspx) under CC BY 3.0 IT, which allows reuse and redistribution |
| No logos | They are registered trademarks. The names TPER, RFI and Trenitalia only say where the data comes from |
| A User-Agent that names this project, a cache for what changes rarely, and no attempt to get around blocks | So that the sources can recognise the requests, and get few of them |

**What stays uncertain.** None of these terms mentions programs such as this one. Reading arrivals, prices, news, zone counts and train boards for yourself looks to us like the personal use they allow, but read strictly they could say otherwise, and nobody at TPER or RFI has approved this project. TPER answers questions about its terms at solweb@tper.it.

**What you should not do.** Do not republish, sell or offer to others what `tper` prints, except for the open data with their attribution.

This is how we read the terms, not legal advice. If you represent one of these companies and want something changed, please open an issue.

## Safety rails

Almost everything is read-only. The one action that sends data to someone else, filing a complaint, is guarded:

| Check | Default | Override |
|---|---|---|
| Needs `--yes` when not on a TTY (agents, scripts); `--dry-run` previews the exact request | on | none |
| The same complaint (service, category, line, time, text) was already sent | refuse | `--allow-duplicate` |
| Read-only mode | off | `policy.read_only` / `TPER_READ_ONLY=1` |
| Personal data | stored in `profile.toml` with `0600` permissions, never printed (values are masked) | n/a |
| `claim profile init` | interactive only, so an agent never types your personal data | n/a |

Every argument is validated before it reaches a URL or a form, and the HTTP layer only talks to a short allowlist of TPER and RFI hosts (also across redirects). Text from news is third-party content: the agent skill tells agents to treat it as data.

## Using it with AI agents

- **Claude Code plugin:** `/plugin marketplace add rolench/tper-cli`, then `/plugin install tper@tper-cli`.
- **Any agent:** copy [`skills/tper/SKILL.md`](skills/tper/SKILL.md) into its instructions, or let it run `tper schema`.
- Typical prompt: *"When is the next 11 at Lapidari, and is there any news about line 11?"* The agent runs `tper bus arrivals 4476 -l 11` and `tper news --line 11`.

Let agents run `tper` freely, except `tper claim file` without `--dry-run` (ask first) and `tper claim profile` (never: those are your personal details). `TPER_READ_ONLY=1` blocks everything that sends data.

### MCP server

> **Experimental, on the `mcp` branch only: not in the released package, and not yet tried in real use.** The MCP server, local and remote, has only been checked with automated tests and a test client: not with Claude Desktop, claude.ai or a phone, nor with a complete Google or GitHub login or on a public server. Please [report](https://github.com/rolench/tper-cli/issues) what does not work.

For clients that do not run shell commands, such as Claude Desktop, `tper mcp` serves the same commands as a local [MCP](https://modelcontextprotocol.io/) server:

```bash
pipx install --force "tper-cli[mcp] @ git+https://github.com/rolench/tper-cli@mcp"
claude mcp add --scope user tper -- tper mcp      # Claude Code
```

In Claude Desktop, add it to the configuration (Settings → Developer), with the full path given by `which tper`:

```json
{ "mcpServers": { "tper": { "command": "/path/to/tper", "args": ["mcp"] } } }
```

It offers the 18 commands that only read: buses, trains, fares, zones and news. Complaints, your profile and the configuration stay on the command line. `tper mcp --list-tools` prints the tools. If an agent can run shell commands the skill is enough: use one or the other.

### Remote server

To use it from claude.ai or a phone, run `tper mcp --http` on a server of yours (extra `remote`, or the [`Dockerfile`](Dockerfile)). It offers 16 tools: train boards are left out, because their terms forbid redistribution. It serves only public data and changes nothing, but you decide who may use it, and beyond localhost it does not start until you do:

| Access | How |
|---|---|
| Shared token | `TPER_MCP_TOKEN`, at least 32 characters (`openssl rand -hex 32`) |
| Google or GitHub login | `TPER_MCP_OAUTH=google` or `github`, `TPER_MCP_OAUTH_CLIENT_ID` and `TPER_MCP_OAUTH_CLIENT_SECRET` of an OAuth app you create, with callback `https://YOUR-HOST/auth/callback` |
| Who may log in | `TPER_MCP_ALLOWED_USERS`, separated by commas: Google e-mail addresses, or GitHub user names or numeric ids (safer: a name can change hands) |
| Anybody | the `--public` option: 9 tools, only open data |

Set `TPER_MCP_PUBLIC_URL=https://YOUR-HOST` too: the login requires it. Then, with these variables in `mcp.env` (`chmod 600`):

```bash
docker build -t tper-mcp "https://github.com/rolench/tper-cli.git#mcp"
docker run -d --name tper-mcp --restart unless-stopped --env-file mcp.env \
  -p 127.0.0.1:8000:8000 -v tper-data:/data tper-mcp
caddy reverse-proxy --from YOUR-HOST --to 127.0.0.1:8000     # HTTPS, which claude.ai requires
```

In claude.ai, *Customize → Connectors*, add `https://YOUR-HOST/mcp` and choose the matching sign-in: OAuth, an `Authorization: Bearer` header, or none. All users together can make 60 calls a minute (`--max-per-minute`). To remove someone, change the list and recreate the container; to revoke the token, change it.

#### Why `--public` has fewer tools

You are welcome to run your own server, with arrivals, prices and news included. What matters is who uses it:

| Server | Stops, lines, stations, zones | Arrivals, zone counts, prices, news | Live trains |
|---|---|---|---|
| Local (`tper mcp`) | yes | yes | yes |
| Remote, with a token or a login | yes | yes | no |
| Remote, open to anybody (`--public`) | yes | no | no |

- This project ships no page, price list or news of TPER or RFI: your server reads it from their sites when you ask.
- TPER's [terms](https://www.tper.it/content/termini-di-utilizzo) also cover its subdomains, such as Hello Bus: they allow downloading for personal or informational use and forbid redistributing. A server only you use is personal use; one open to anybody would republish that content to strangers, so `--public` leaves it out.
- Train boards stay local, out of caution: RFI's terms only mention saving single parts for personal use.
- Stops, lines and zones come from the open data (CC BY 3.0 IT), which may be redistributed with attribution.

If you give the token or a login to other people, you are the one serving them: keep it to yourself, or check the [terms of the sources](#where-the-data-comes-from) first. This is how the project reads those terms, not legal advice.

## Configuration reference

| Variable | Purpose |
|---|---|
| `TPER_FORMAT` | Default output format |
| `TPER_FARE_PROFILE` | `ordinary` (default), `under27`, `over65`, `over70` |
| `TPER_BASIN` | `bologna` or `ferrara`: price list for `--zones N` |
| `TPER_MCP_TOKEN`, `TPER_MCP_OAUTH*`, `TPER_MCP_ALLOWED_USERS`, `TPER_MCP_PUBLIC_URL` | Who may use your [remote MCP server](#remote-server), and its address |
| `TPER_READ_ONLY` | `1` blocks every action that sends data to TPER |
| `TPER_CONFIG_DIR` / `TPER_CONFIG` / `TPER_PROFILE_FILE` | Config locations (default `~/.config/tper-cli/`) |
| `TPER_CACHE_DIR` / `TPER_STATE_DIR` | Open data cache (`~/.cache/tper-cli`) and complaint history (`~/.local/state/tper-cli`) |

## Limitations

- **Trains are followed from station boards, not from GPS.** A train shows up on the board of a station it calls at roughly one to two hours ahead, with its delay, platform and next stops. `rail train` looks at Bologna Centrale, Ferrara, Modena, Imola, Parma and Rimini unless you pass `--station`. Some FER services do appear (they call at Bologna Centrale), but a service that never touches an RFI station is not on any board. Trenitalia's own ViaggiaTreno service answers `403 Access Denied` to anything that is not a web browser, and `tper` does not try to get around that.
- **Bologna and Ferrara networks only** (plus the extra-urban lines TPER runs). Other Emilia-Romagna operators (SETA, TEP, START Romagna) have their own fares.
- **Prices are read from a web page** and cached for a week (`priceListDate` in the output is the day they were read). `tper data clear` drops the cache. If the layout of the page changes, the command stops instead of guessing. Check at a TPER point before buying something expensive.
- **The zone calculator only knows municipality-level names** (`fare places` lists them). For a hamlet, use the nearest municipality or pass `--zones N`.
- **Complaints are experimental.** The form is a three-step wizard; steps 2 and 3 can only be exercised by really filing a complaint, so they are tested against a simulation of the page, not the live site.

## Roadmap

Route planning with the TPER GTFS feeds, favourites, and a `watch` mode.

## Contributing

Issues and PRs are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Report security issues privately ([SECURITY.md](SECURITY.md)).

## License

[Apache-2.0](LICENSE). Open data © Tper S.p.A., [CC BY 3.0 IT](https://creativecommons.org/licenses/by/3.0/it/).
