"""Support `python -m cryptoquanttrading` without installation of the console script."""

from cryptoquanttrading.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
