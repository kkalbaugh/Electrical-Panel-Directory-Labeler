# Electrical Panel Directory

A small web app that documents an electrical panel and prints a directory for it.
It starts with a blank **Woodcliff main panel**: 200 A, 30 spaces, up to 40 circuits,
and Feeder Lines 1-14. You can add as many other panels as you like.

- **Panel directory** laid out like the real panel, odd spaces on the left and even on the
  right: load, amps, AFCI/GFCI protection, locations, wire size and feeder line.
- **Locations**: tag each breaker with every room or outdoor spot it feeds and the floor it
  is on, filter by room or floor, and look up which breakers feed a room.
- **Live capacity** at the top: active circuits, spaces remaining, circuit positions
  remaining, and AFCI/GFCI-protected circuits.
- **Feeder lines** cross-referenced with the circuits they feed. The link is stored once,
  on the circuit, so the two lists can't disagree.
- **Printing**: a letter sheet (directory, feeder schedule, breakers by location) and a door insert that you
  size to your panel's card holder and cut along the corner marks.
- **Import and export** as Excel, CSV or JSON.
- **For AI agents**: a read-only MCP server, so an assistant can answer "which breaker is the
  dishwasher on?".

## Run it

You need Docker.

```sh
docker compose up -d --build
```

Open http://localhost:8080. Use another port with `PANEL_PORT=9000 docker compose up -d`.
On Linux, first let the app's user write to the data folder:
`mkdir -p data && sudo chown 10001:10001 data`.

**There is no login.** Anyone who can reach the address can view and edit (agents using MCP can
only view), so keep it on
your home network and don't expose it to the internet.

## On the Proxmox server

The app runs in container **108 `panel-directory`** (Debian 13 with Docker), at
http://192.168.3.34:8080, and starts with the server. Its address comes from DHCP, so
reserve it in the router. After committing a change, deploy it with:

```sh
sh deploy/push-to-proxmox.sh
```

This needs SSH key access to the container. It sends the committed code to
`/opt/panel-directory`, rebuilds, and waits until the app reports healthy.
`/opt/panel-directory/.deployed-commit` names the commit that is running.

## Let AI agents read it (MCP)

The app is also an MCP server, at `/mcp` on the same address. Connect Claude Code with:

```sh
claude mcp add --transport http --scope user panel-directory http://192.168.3.34:8080/mcp
```

Other agents need the same address and the "Streamable HTTP" transport, with no login. The
agent has to run on your home network: cloud services, including connectors added on
claude.ai, can't reach it.

| Tool | What it answers |
|---|---|
| `panel_find_circuits` | Which breaker controls a device, room, floor, space number or feeder line |
| `panel_get_directory` | One whole panel: details, capacity, open spaces, every circuit, things to check |
| `panel_list_locations` | Every room and outdoor spot with the circuits that feed it |
| `panel_list_feeders` | Feeder lines with their cable, route and circuits |
| `panel_list` | Which panels are on record |

The tools can't change anything. Requests from web pages are refused.

## How spaces and circuits are counted

| Breaker | Spaces | Circuits | Circuit positions |
|---|---|---|---|
| 1-pole, 120 V | 1 | 1 | 1 |
| 2-pole, 240 V | 2, on the same side (3 and 5) | 1 | 2 |
| Tandem, 120 V | 1 | 2 (A and B) | 2 |
| 2-pole tandem (quad): two 240 V circuits | 2, on the same side | 2 (Outer and Inner) | 4 |
| Triplex: a 240 V circuit between two 120 V ones | 2, on the same side | 3 (Top, Middle, Bottom) | 4 |

A panel labeled 30/40 has 30 spaces and 40 circuit positions. Set yours under **Panel details**.
The app refuses overlapping breakers, a breaker that runs past the last space, and more
positions than the panel allows. Mark a breaker that feeds nothing as **Spare**: it takes
space but isn't an active circuit.

**Things to check** lists softer problems, such as a breaker that looks too large for its
wire. It compares common 60 °C limits and doesn't know about motors, long runs or local
rules, so treat it as a reminder and not a code ruling.

## Back up and restore

Each panel is one readable JSON file in `data/panels`. The last 50 versions of each are in
`data/backups`, and deleted panels go to `data/trash`.

- **Back up:** choose **Import or export**, then **JSON**, or copy the `data` folder.
- **Restore:** import that JSON file, or a file from `data/backups`, into any panel.

`data` is left out of git because it describes your home. If the repo is private and you
want your panel versioned with it, export the JSON and commit it, for example in `panels/`.

## Work on the code

```sh
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt      # .venv/bin/pip on Linux and macOS
.venv/Scripts/python -m pytest
.venv/Scripts/python -m uvicorn app.main:from_environment --factory --reload
```

| Path | What it does |
|---|---|
| `app/rules.py` | All counting, limits and warnings |
| `app/models.py` | What a panel file contains |
| `app/storage.py` | Saving, backups, and refusing edits based on an old version |
| `app/transfer.py` | Excel, CSV and JSON import/export |
| `app/static/` | The editor and print pages (plain JavaScript, no build step) |
| `templates/` | The blank panel used on first start |
