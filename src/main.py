#!/usr/bin/python3
# SPDX-License-Identifier: Apache-2.0
"""Executable entry point.

Works both from a source checkout (``python3 -m juno``) and from the Flatpak
(``python3 /app/share/io.github.kikaraage.Juno/main.py``).
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from juno.application import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
