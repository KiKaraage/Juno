---
name: screenshot-feed
description: Browse temporary Juno captures as a live feed grouped by capture session. Use when reviewing recent screenshots, comparing width tiers, or locating a capture from a verification pass.
---

# Serve the temporary captures instead of copying them into the repo

**Trigger:** You need to look at several screenshots produced by `screenshot-capture`, or find a capture from an earlier verification pass.

## Start

`tools/screenshot_feed.py` serves a live feed from `/tmp/opencode` over loopback only:

```sh
python3 tools/screenshot_feed.py
# http://127.0.0.1:8765/
```

Use `--dir` for another capture folder and `--port` if 8765 is taken. The server rescans on every request, so the refresh icon picks up new PNGs. Nothing is written into the repo.

## Why a server, not a repo HTML file

The Review pane browser blocks `file://` image subresources with `net::ERR_BLOCKED_BY_CLIENT`, so an HTML file in the repo that links to `/tmp` shows broken images. Serve the folder over loopback instead. The handler resolves each `/img/` path under the capture root and rejects anything outside it.

## Reading the feed

- One horizontal strip per capture session, that is one temporary folder. Sessions run newest first and the heading carries the session's latest mtime.
- Inside a strip, captures run newest first from left to right. Drag with the pointer, use the `<` and `>` buttons in the group heading, or scroll the strip. The header up and down buttons move between sessions.
- Each caption gives the place, the real PNG dimensions read from the IHDR header, the tier from the filename when present, and the file mtime. Open a thumbnail for full size.
- Filename width labels can be wrong: a `360` capture measured `416x900` on this host. Trust the reported dimensions.

## Verify

Open the page and confirm the PNG count in the header matches `find <dir> -name '*.png' | wc -l`. If a PNG is missing, check the capture root and the `--dir` argument before blaming the renderer.
