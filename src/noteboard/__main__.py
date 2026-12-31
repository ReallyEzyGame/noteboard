"""Allow running Noteboard via `python3 -m noteboard`."""

from __future__ import annotations

from noteboard.main import main

if __name__ == "__main__":
    raise SystemExit(main())
