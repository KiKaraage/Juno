#!/usr/bin/env python3
"""Serve a live feed of temporary Juno screenshots.

The feed lives in the repo but reads its images from the temporary capture
folder on every request. Binds to loopback only and never serves paths outside
that folder.
"""
from __future__ import annotations

import argparse
import datetime
import html
import http.server
import pathlib
import re
import tempfile
import urllib.parse

DEFAULT_DIR = pathlib.Path(tempfile.gettempdir())
WIDTHS = {"360": "phone", "500": "compact", "1024": "regular", "1280": "regular",
          "360-tall": "phone"}

CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #101114; color: #e6e6e8;
       font: 14px/1.5 system-ui, sans-serif; }
header { position: sticky; top: 0; z-index: 10; display: flex;
         align-items: center; gap: 14px; padding: 10px 24px; white-space: nowrap;
         background: #17181c; border-bottom: 1px solid #2a2c33; }
h1 { margin: 0; font-size: 16px; font-weight: 650; }
header p { margin: 0; color: #9a9da8; font-size: 12px; }
.header-actions { display: flex; align-items: center; gap: 6px;
                  margin-left: auto; }
.icon-btn { display: inline-flex; align-items: center; justify-content: center;
            width: 26px; height: 26px; padding: 0; border-radius: 6px;
            color: #9a9da8; background: transparent;
            border: 1px solid #2a2c33; cursor: pointer; font-size: 16px;
            line-height: 1; }
.icon-btn:hover { color: #e6e6e8; background: #2a2c33; }
main { padding: 20px 24px 60px; max-width: 1500px; margin: 0 auto; }
.group-head { display: flex; align-items: center; gap: 12px; margin: 34px 0 14px;
              padding-bottom: 8px; border-bottom: 1px solid #2a2c33; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .08em;
     color: #9a9da8; margin: 0; }
.group-nav { display: flex; gap: 6px; margin-left: auto; }
.group-nav button { display: inline-flex; align-items: center; justify-content: center;
                    width: 28px; height: 28px; padding: 0; border-radius: 50%;
                    cursor: pointer; background: #17181c; color: #9a9da8;
                    border: 1px solid #2a2c33; }
.group-nav button:hover { color: #e6e6e8; background: #2a2c33; }
.session { margin-bottom: 40px; scroll-margin-top: 56px; }
.strip { display: flex; gap: 16px; overflow-x: auto; padding: 2px 2px 14px;
         cursor: grab; scrollbar-color: #3a3d47 #17181c; scrollbar-width: thin; }
.strip.dragging { cursor: grabbing; }
.strip:focus-visible { outline: 2px solid #8ab4f8; outline-offset: 2px; }
.strip img { user-select: none; -webkit-user-drag: none; }
.strip figure { flex: 0 0 360px; margin: 0;
                background: #17181c; border: 1px solid #2a2c33;
                border-radius: 10px; overflow: hidden; }
.strip .thumb { display: block; height: 520px; background: #0b0b0d; }
.strip .thumb img { display: block; width: 100%; height: 100%;
                    object-fit: contain; }
.strip .thumb:hover { background: #16171c; }
figcaption { padding: 10px 12px 2px; display: flex;
             justify-content: space-between; align-items: baseline; gap: 8px; }
.title { font-weight: 600; }
.meta { color: #9a9da8; font-size: 12px; white-space: nowrap; }
.path { color: #6f7280; font-size: 11px; padding: 0 12px 10px;
        word-break: break-all; }
.empty { color: #9a9da8; padding: 40px 0; }
"""

DRAG_JS = """
<script>
const sessions = [...document.querySelectorAll('.session')];
function goToGroup(step) {
  let index = 0;
  sessions.forEach((session, n) => {
    if (session.offsetTop <= window.scrollY + 12) index = n;
  });
  index = Math.max(0, Math.min(sessions.length - 1, index + step));
  sessions[index].scrollIntoView({behavior: 'smooth', block: 'start'});
}
document.querySelector('.group-up').onclick = () => goToGroup(-1);
document.querySelector('.group-down').onclick = () => goToGroup(1);
for (const strip of document.querySelectorAll('.strip')) {
  let down = false;
  let startX = 0;
  let startScroll = 0;
  let moved = false;
  strip.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    down = true;
    moved = false;
    startX = event.clientX;
    startScroll = strip.scrollLeft;
    strip.setPointerCapture(event.pointerId);
    strip.classList.add('dragging');
  });
  strip.addEventListener('pointermove', event => {
    if (!down) return;
    const delta = event.clientX - startX;
    if (Math.abs(delta) > 4) moved = true;
    strip.scrollLeft = startScroll - delta;
  });
  const end = event => {
    if (!down) return;
    down = false;
    strip.classList.remove('dragging');
    strip.releasePointerCapture(event.pointerId);
  };
  strip.addEventListener('pointerup', end);
  strip.addEventListener('pointercancel', end);
  strip.addEventListener('click', event => {
    if (moved) {
      event.preventDefault();
      event.stopPropagation();
      moved = false;
    }
  }, true);
  const session = strip.closest('.session');
  session.querySelector('.strip-prev').onclick = () =>
    strip.scrollBy({left: -strip.clientWidth, behavior: 'smooth'});
  session.querySelector('.strip-next').onclick = () =>
    strip.scrollBy({left: strip.clientWidth, behavior: 'smooth'});
}
</script>
"""


def image_url(root: pathlib.Path, path: pathlib.Path) -> str:
    rel = path.relative_to(root).as_posix()
    return "/img/" + urllib.parse.quote(rel)


def label(path: pathlib.Path) -> tuple[str, str, str]:
    group = path.parent.name
    name = path.stem
    match = re.match(r"^(.*?)(\d{3,4}(-tall)?)?(b)?$", name)
    place = (match.group(1).rstrip("-") if match else name) or "capture"
    width = match.group(2) if match and match.group(2) else "?"
    tier = WIDTHS.get(width, "")
    return group, place, f"{width}{' ' + tier if tier else ''}"


def collect(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in root.rglob("*.png") if p.is_file())


def newest(paths: list[pathlib.Path]) -> float:
    return max(p.stat().st_mtime for p in paths)


def png_size(path: pathlib.Path) -> str:
    with path.open("rb") as stream:
        head = stream.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return "?"
    width = int.from_bytes(head[16:20], "big")
    height = int.from_bytes(head[20:24], "big")
    return f"{width}x{height}"


def build_html(root: pathlib.Path) -> str:
    files = collect(root)
    groups: dict[str, list[pathlib.Path]] = {}
    for path in files:
        groups.setdefault(path.parent.name, []).append(path)

    out = [
        "<!doctype html><html><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>Juno screenshot feed</title><style>", CSS, "</style></head><body>",
        "<header><h1>Juno screenshot feed</h1>",
        f"<p>{len(files)} PNGs under <code>{html.escape(str(root))}</code> &middot; "
        f"read at {datetime.datetime.now():%H:%M:%S}</p>",
        "<div class='header-actions'>"
        "<button class='icon-btn group-up' title='Previous group' aria-label='Previous group'>"
        "<svg viewBox='0 0 24 24' width='14' height='14' fill='none' stroke='currentColor' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
        "<path d='m18 15-6-6-6 6'/></svg></button>"
        "<button class='icon-btn group-down' title='Next group' aria-label='Next group'>"
        "<svg viewBox='0 0 24 24' width='14' height='14' fill='none' stroke='currentColor' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
        "<path d='m6 9 6 6 6-6'/></svg></button>"
        "<a class='icon-btn refresh' href='/' title='Refresh' aria-label='Refresh'>"
        "<svg viewBox='0 0 24 24' width='15' height='15' fill='none' "
        "stroke='currentColor' stroke-width='2' stroke-linecap='round' "
        "stroke-linejoin='round'><path d='M21 12a9 9 0 1 1-2.64-6.36'/>"
        "<path d='M21 3v6h-6'/></svg></a></div></header><main>",
    ]
    if not files:
        out.append("<p class='empty'>No PNGs found yet.</p>")
    for group in sorted(groups, key=lambda g: newest(groups[g]), reverse=True):
        paths = sorted(groups[group], key=lambda p: p.stat().st_mtime, reverse=True)
        stamp = datetime.datetime.fromtimestamp(newest(paths))
        out.append(
            f"<section class='session' aria-label='{html.escape(group, quote=True)}'>"
            "<div class='group-head'>"
            f"<h2>{html.escape(group)} &middot; {len(paths)} &middot; {stamp:%d %b %H:%M}</h2>"
            "<div class='group-nav'>"
            "<button class='strip-prev' aria-label='Scroll left'>"
            "<svg viewBox='0 0 24 24' width='13' height='13' fill='none' stroke='currentColor' "
            "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
            "<path d='m15 18-6-6 6-6'/></svg></button>"
            "<button class='strip-next' aria-label='Scroll right'>"
            "<svg viewBox='0 0 24 24' width='13' height='13' fill='none' stroke='currentColor' "
            "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
            "<path d='m9 18 6-6-6-6'/></svg></button>"
            "</div></div>"
            "<div class='strip' tabindex='0'>"
        )
        for path in paths:
            _, place, width = label(path)
            tier = width.split()[-1] if " " in width else ""
            size = png_size(path)
            dimension = f"{size} {tier}".strip()
            stamp = datetime.datetime.fromtimestamp(path.stat().st_mtime)
            url = image_url(root, path)
            out.append(
                "<figure>"
                f"<a class='thumb' href='{url}' target='_blank' rel='noopener'>"
                f"<img loading='lazy' src='{url}' alt='{html.escape(place)} {html.escape(dimension)}' draggable='false'>"
                "</a>"
                f"<figcaption><span class='title'>{html.escape(place)}</span>"
                f"<span class='meta'>{html.escape(dimension)} &middot; {stamp:%d %b %H:%M}</span></figcaption>"
                f"<div class='path'>{html.escape(str(path))}</div></figure>"
            )
        out.append("</div></section>")
    out.append(DRAG_JS)
    out.append("</main></body></html>")
    return "\n".join(out)


class Handler(http.server.BaseHTTPRequestHandler):
    root = DEFAULT_DIR

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            body = build_html(self.root).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        elif path.startswith("/img/"):
            rel = urllib.parse.unquote(path[len("/img/"):])
            target = (self.root / rel).resolve()
            if (not target.is_relative_to(self.root.resolve()) or not target.is_file()
                    or target.suffix.lower() != ".png"):
                self.send_error(404, "not a PNG under the capture folder")
                return
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
        else:
            self.send_error(404, "not found")
            return
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=pathlib.Path, default=DEFAULT_DIR,
                        help="temporary capture folder (default: system temp directory)")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    Handler.root = args.dir.resolve()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Screenshot feed: http://127.0.0.1:{args.port}/  ->  {Handler.root}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
