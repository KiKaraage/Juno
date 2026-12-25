# Clipboard text write in Blood: hypotheses and approaches

Status: Approach B landed in `juno/main.blood` (`Runner.next` loop,
pending-copy drain with a `bool`-gated toast). Approach A remains
the upstream proposal. The Blood port currently has no Copy
action. The Python app writes the clipboard from three places:
Copy summary (`juno/window.py` `copy()`), Copy health details
(`copy_health()`), and Copy details (`copy_details()`, per record via
`entry_copy_text`). All three call `juno/clipboard.py:write_text`,
which sets a `GObject.TYPE_STRING` value through
`GdkClipboard.set()` because `set_text()` is not introspectable in
GTK 4. A failed write (no display) returns `False`; the copy actions
still show their copied toast today. Keep that contract in mind for
every approach below: a write that silently does nothing and a toast
that claims success must not ship together.

## What exists in vendored `ui` (verified 2026-12-25, toolchain 0.0.23)

The host layer already implements clipboard on Linux and exposes it
to Blood code, but the app runner does not surface it to Juno's
`draw`/`on` callbacks:

- `vendor/ui/slab/field.blood:691` `host_clipboard_read(host) -> Option<str>`
  and line 705 `host_clipboard_write(host, text) -> bool`, both
  `needs { ui.WindowHost }`. They call
  `ui.WindowHost.clipboard_read/write`.
- `vendor/ui/window/core.blood:566/571` wraps the same calls as
  `Window.clipboard_read` / `Window.clipboard_write(sh, text)`.
- `vendor/ui/linux/wayland_linux.c:1350` `wayland_clipboard_write`
  and X11 `x11_clipboard_write` in `vendor/ui/linux/x11_linux.c:1318`
  back `blood_ui_clipboard_write` in
  `vendor/ui/linux/shell_linux.c:2422`. Wayland offers
  `text/plain;charset=utf-8`, `UTF8_STRING`, `text/plain`; X11 owns
  the `CLIPBOARD` selection. Both clear on empty text.

What Juno calls today is `ui.app.run(title, w, h, state, draw, on)`
(`vendor/ui/app/runner.blood:2770`). Internally it opens a
`Runner<Main, Msg>`, leases the slot per draw, and calls
`on(mut s, msg, mut sink)` with a `ui.Cmds<Msg>` sink. Neither
callback receives the `Window`, the `Scene`, or the host handle:

- `vendor/ui/app.blood:12` `Effect<Msg>` has `Send`, `After`,
  `Focus`, `Animate`, `Quit`, `Fullscreen`, `Authority`. No
  clipboard effect exists.
- `Cmds` (`vendor/ui/app.blood:46`) offers `send`, `after`,
  `focus`, `animate`, `quit`, `fullscreen`, `scope`,
  `set_enabled`, `revoke`, `retire`. No clipboard method.
- The scene clipboard (`vendor/ui/step.blood:167` `clipboard: str`,
  line 169 `clipboard_dirty`, field-scoped copy/cut in
  `vendor/ui/slab/field.blood:754`) is flushed by
  `sync_field_clipboard_out(scene, host_handle)` from inside the
  runner (`vendor/ui/app/runner.blood:973` and `:2562`), never from
  app code. Setting scene state from Juno is not possible through
  `ui.app.run`.

So the missing piece is one seam between app code and the runner:
either a `Cmds.clipboard_write(text)` effect, or a host handle made
available to `on`. Everything below is a way to add that seam, or
to work around its absence.

## Approach A: upstream `Cmds` clipboard effect (preferred)

Hypothesis: the clean fix is a new `Effect.ClipboardWrite { text }`
variant plus `Cmds.clipboard_write(text)`, drained by
`Runner.next`/`ui.app.run` next to the existing
`sync_field_clipboard_out` flush. The runner already owns the live
`WindowSlot`, the `Scene`, and `host_handle()`; draining the effect
there matches how `Focus` and `Animate` are handled and keeps the
write on the main thread, inside the turn that produced it.

Why this is the right shape:

- Juno's `on` stays pure state mutation plus one `cmds` call,
  exactly like `Refresh` and `Quit` today.
- The write result can feed back as a message
  (for example `CopyWritten(bool)`) so the toast only claims success
  when the host accepted the text. The Python app shows the toast
  unconditionally; the Blood port should do better, not worse.
- Field selection copy (Cmd+C in a text field) already flows through
  the same flush, so one more writer does not add a new lifetime.

Cost: upstream change in vendored `ui` (`vendor/ui/app.blood`,
`vendor/ui/app/runner.blood`), carried until upstream accepts it.
That is the same vendoring bargain already accepted for the
`#pragma comment(lib)` patch (`blood-port-state.md`, vendored `ui`
row). Test: fake host (`ui.inspect.test` / `FakeShell`) records the
write; native smoke copies a summary line and reads it back with the
host clipboard read.

Open question: should the effect carry the text by move, and should
empty text clear the clipboard (host behaviour today) or be rejected
in `Cmds`? Prefer move, and let the app decide to skip empty text.

## Approach B: `Runner.next` loop in `juno.main` (no upstream change)

Hypothesis: replace `ui.app.run` with an explicit
`Runner.open` + `while runner.next(...)` loop in
`juno/main.blood`, mirroring `vendor/ui/app/runner.blood:2770`.
`Runner.next` (`runner.blood:2680`) takes `shell`, `draw`, and
`update` closures and returns `false` on exit. Between turns, Juno
code can call `Runner.with_window` (`runner.blood:804`) or
`Runner.window_handle(id)` (`runner.blood:693`) to get the live
handle, then call `ui.engine.host_clipboard_write(handle, text)`
directly. A pending-copy field on `State` set by `on` is drained by
the loop body after `next` returns.

Why it can work: the runner is public API in the vendored tree, the
handle lookup is already there for `set_title`
(`runner.blood:242`), and `Window.clipboard_write` shows the exact
call Juno would make (`vendor/ui/window/core.blood:571`).

Costs and risks:

- Juno owns the turn loop, so window declaration, quit policy, and
  wake handling become Juno's problem. `ui.app.run` currently hides
  all of that, including the `opened`/`return 2` path when the window
  fails to open.
- Draining after `next` returns means the write happens outside the
  event turn that requested it. One frame of lag is invisible to the
  user, but the ordering with a following `Cmds.quit()` must be
  pinned: flush pending copy before honouring quit, or the text the
  user just copied is lost.
- `Runner.with_window` leases the slot; calling
  `host_clipboard_write` while leased needs care not to re-enter
  draw. The safe window is between `next` calls, with no lease held.

This approach is credible as a stopgap and as evidence for Approach
A: if the loop rewrite proves uneventful, upstream can adopt the
effect with confidence.

## Approach C: scene clipboard via a field (no runner change)

Hypothesis: Cmd+C in a focused text field writes the selection
through `field_copy` (`vendor/ui/slab/field.blood:754`) into
`Scene.clipboard`, sets `clipboard_dirty`, and the runner flushes
it via `sync_field_clipboard_out`. Could Juno reuse that path by
putting the summary text into a hidden or read-only field, selecting
it, and synthesising a copy chord?

Assessment: probably not viable from `ui.app.run`. Juno has no
handle to the `Scene`, no way to set `Scene.clipboard` or
`clipboard_dirty`, and no public `Scene.copy` entry that takes
arbitrary text; `field_copy` reads the field selection from scene
state. Synthesising keys would fight focus and IME state in the
search field. List this only to reject it: the scene clipboard is
field-owned by design, and arbitrary app text is not a selection.

## Approach D: external helper process (`wl-copy` / `xclip`)

Hypothesis: since `collect()` already shells out to `systemctl` and
`journalctl`, a Copy action could shell out to `wl-copy` (Wayland)
or `xclip -selection clipboard` (X11) with the text on stdin.

Verified on this host (2026-12-25): `xclip` is installed at
`/usr/bin/xclip`; `wl-clipboard` was then installed by the user on
request (`sudo apt install -y wl-clipboard`, Debian package
`wl-clipboard` 2.2.1-2 in the local apt cache), so `wl-copy` is now
present alongside `xclip`; `WAYLAND_DISPLAY` is set and `DISPLAY`
is empty, so the live session is Wayland. Presence is not a
measurement: no copy through either helper has been exercised yet,
and `xclip` remains the wrong tool here unless XWayland bridging
happens to work, which must be measured, not assumed.

Problems beyond availability:

- Wayland clipboard ownership lives with the source client. When
  Juno exits, data served by a short-lived `wl-copy` process dies
  with it unless the helper daemonises and stays resident; `xclip`
  forks to hold the selection for the same reason. A fire-and-forget
  `Process.run` would silently give an empty clipboard after exit.
- Each helper has its own failure modes (no compositor, no
  `wl-copy`, sandboxed PATH) and none of them report through the
  `WindowHost` path the rest of the toolkit uses.
- The Python app does not do this; it uses the display clipboard
  directly. Approach D would be a Blood-only detour with the worst
  lifetime semantics of the four.

Keep as last resort only, behind the same `bool` result contract,
and only if Approaches A and B both fail.

## Recommendation

1. Try Approach B first in a scratch branch: it needs no upstream
   edit, it proves the handle path end to end, and its loop body is
   the draft of the upstream effect drain.
2. If B works, propose Approach A upstream (new `Effect` variant,
   drain in `Runner.next` and `ui.app.run`), and carry the vendored
   patch meanwhile, exactly like the `#pragma comment(lib)` patch.
3. Wire the three Python copy actions only after the seam exists:
   Copy summary from Overview, Copy health details from Overview,
   Copy details per log entry once detail pages land. Each shows
   its toast only on a `true` result.
4. Verification per approach: VM tests assert the pending-copy state
   transition; native smoke runs the binary under `timeout`, sends
   the copy message, and reads the clipboard back through a second
   host call (or `host_clipboard_read`) in the same process. Record
   the exact command and exit code in `blood-port-state.md` before
   checking the deferred item.

## Not measured

- Whether `xclip` under XWayland on this Wayland session writes a
  selection readable by native Wayland clients (Approach D).
- The `wl-paste` round-trip for Approach B from this shell: the
  compositor lacks `wlr-screencopy` (`grim` refused) and `wl-paste`
  blocks on read (also for a `wl-copy` sentinel), so the external
  read-back could not be completed here. The in-process
  `host_clipboard_write` bool and a clean GUI smoke are the
  evidence; remeasure with `wl-paste` on a compositor that answers.
- Upstream appetite for a `Cmds` clipboard effect; no issue filed.
