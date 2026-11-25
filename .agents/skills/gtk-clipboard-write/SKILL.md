---
name: gtk-clipboard-write
description: Write text to the clipboard in GTK4 Python without set_text. Use when a copy action raises AttributeError that GdkWaylandClipboard or GdkX11Clipboard has no attribute set_text, or when adding a copy action to a GTK4 app.
---

# Use a GValue, not GdkClipboard.set_text

**Trigger:** a copy action raises `AttributeError: 'GdkWaylandClipboard' object has no attribute 'set_text'` (or `GdkX11Clipboard`). The same call fails on every backend.

## Why it fails

In current GTK 4 GIR, `gdk_clipboard_set_text`, `gdk_clipboard_set_value` and `gdk_clipboard_set` are all marked `introspectable="0"`. PyGObject therefore does not generate `Gdk.Clipboard.set_text`. The generated Python name `Gdk.Clipboard.set` maps to `gdk_clipboard_set_value`, not to the variadic `gdk_clipboard_set`, and takes a `GObject.Value`.

## The fix

```python
import gi
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GObject

def write_text(value: str, display: Gdk.Display | None = None) -> bool:
    display = display if display is not None else Gdk.Display.get_default()
    if display is None:
        return False
    content = GObject.Value()
    content.init(GObject.TYPE_STRING)
    content.set_string(value)
    display.get_clipboard().set(content)
    return True
```

`display.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(content))` also works, but `set` is the direct replacement and needs no ContentProvider.

## Feedback loop

Reproduce and verify against a real clipboard with Xvfb, since a headless shell has `Gdk.Display.get_default() is None`:

```sh
GDK_BACKEND=x11 xvfb-run -a python3 clipboard-loop.py
```

The loop must call `Gtk.init_check()` first, write with the helper, then read back with `clipboard.read_text_async(None, callback)` on a `GLib.MainLoop` and assert the exact string. Before the fix it fails with the AttributeError above; after the fix it prints PASS.

Checking `dir(Gdk.Clipboard)` is enough to spot the missing method, but it is not enough to verify the replacement. Always read the value back.

## Keep it testable

Put the write in its own small module that imports only Gdk and GObject. `juno/window.py` needs `luma_appkit`, so the `unittest discover` suite cannot import it. A helper module accepts an injected `display`, letting a unit test use a fake clipboard whose only method is `set`.
