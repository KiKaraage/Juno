---
name: snapshot-cache-shape-compat
description: Keep Juno launchable when a persisted snapshot predates a model field change. Use when adding, widening or renaming a Snapshot field, a BootInfo row, or any nested list that `snapshot_from_dict` decodes.
---

# The saved snapshot outlives the code that wrote it

**Trigger:** You changed the shape of anything inside `Snapshot`, `BootInfo`, `Unit` or another nested dataclass, and the unit suite still passes.

## The trap

`snapshot_from_dict()` in `juno/model.py` rebuilds dataclasses from JSON with `BootInfo(**{...})` and `Snapshot(...)`. Dataclass construction accepts a stored list as-is, so a row written by older code keeps the old width and type. The field you widened is now `list[tuple[str, float]]`-shaped while every annotation says `list[tuple[str, float, float]]`. The unit suite loads only `data/fixtures/snapshot.json`, which you just regenerated, so nothing fails.

The crash then happens at the first render and only on a machine with a saved snapshot. A `ValueError: not enough values to unpack` during `OverviewPage._boot` aborted `JunoWindow.__init__` inside `do_activate`, and GApplication exited 0 with no window and no traceback. It reads as "the app cannot launch".

## Rules

- Give every decoded list a width check in one place:

  ```python
  for key, width in (("slowest", 3), ("steps", 3)):
      item[key] = [tuple(row) for row in item.get(key, [])
                   if isinstance(row, (list, tuple)) and len(row) == width]
  ```

- Do the same in the view. Unpack with a guard, not in the `for` target: `for row in rows: if len(row) != 3: continue; name, start, finish = row`. A pure, cheap guard in the render path beats a saved snapshot that takes down the process.
- Decide per field. A wrong-width row becomes empty, not migrated, when the old values cannot be re-derived. A missing optional field is fine because the dataclass default applies.
- Test the shape the app actually failed on. Build the dict from the real failing cache row by hand in `tests/test_model.py` and assert it loads, not just that current exports round-trip.
- Apply the same width or dict check to every new `BootInfo` list. `blame` and `user_blame` are 2-wide tuple lists; `critical_chain` and `user_critical_chain` are lists of dicts. `snapshot_from_dict` filters allowed field names, so a missing field defaults to empty, but a stored wrong-width row survives unless the decoder drops it.
- The boot analysis drill-down must unpack each row with a width guard. A bad row in a persisted snapshot must not take down `JunoWindow.__init__`.

## Verify

The suite cannot see this class of bug, and the cache is easy to mistake for an export. `snapshot_cache.cache_path()` is `GLib.get_user_cache_dir()/<app-id>/last-good.json`, so inside the Flatpak that is `~/.var/app/io.github.kikaraage.Juno/cache/io.github.kikaraage.Juno/last-good.json`. The exported copy at `get_user_data_dir()/juno/snapshot.json` is a different file and is never loaded at startup.

Run the check **inside** the sandbox. Outside it, `cache_path()` points at `~/.cache/<app-id>/`, which does not exist, so a host-side script quietly tests nothing:

```sh
flatpak run --command=python3 io.github.kikaraage.Juno -c '
import json, sys
from pathlib import Path
sys.path.insert(0, "/app/share/io.github.kikaraage.Juno")
from juno import snapshot_cache
raw = json.loads(snapshot_cache.cache_path().read_text())
raw["boots"][0]["slowest"] = [["flatpak-portal.service", 1795871046.093859]]
copy = Path("/tmp/old-cache.json")
copy.write_text(json.dumps(raw))
print("loaded:", snapshot_cache.load(copy).boots[0].slowest)
'
```

Expect an empty list, not a traceback. A fixed build also rewrites the cache on its next save, so plant the old row in a copy rather than editing the original. Then build `JunoWindow` inside the sandbox and print any exception under `GLib.idle_add`, as in `juno-headless-gtk-harness`. Rebuild and relaunch, and read exit status as described in `lumaui-fix-verification-loop`: exit 0 is not evidence of success.

Do not delete the cache to "fix" a launch. Keeping it is what proves the compatibility guard works, and a machine without a live host helper depends on it. See `snapshot-cache-fallback` for what the saved snapshot is for.