"""Allow ``python3 -m juno`` from a source checkout."""
from __future__ import annotations

from .application import main

if __name__ == "__main__":
    raise SystemExit(main())
