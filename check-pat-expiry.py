#!/usr/bin/env python3
"""Warn if GH_TOKEN is within 14 days of expiry. Warns once per day per project."""

import datetime
import os
import sys

WARN_DAYS = 14


def _guard_dir():
    return os.path.join(
        os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
        "pat-expiry-warned",
    )


def read_expires_from_env_file():
    """Read GH_TOKEN_EXPIRES from .env file in current directory."""
    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.isfile(env_path):
        return None
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("GH_TOKEN_EXPIRES="):
                val = stripped.split("=", 1)[1].strip()
                return val if val else None
    return None


def guard_path_for_project(guard_dir=None):
    """Return the once-per-day guard file path for the current project."""
    project = os.path.basename(os.getcwd())
    today = datetime.date.today().isoformat()
    base = guard_dir if guard_dir is not None else _guard_dir()
    return os.path.join(base, f"{project}-{today}")


def already_warned_today(guard_dir=None):
    """Check if we already warned about this project today."""
    return os.path.isfile(guard_path_for_project(guard_dir))


def mark_warned_today(guard_dir=None):
    """Create the guard file so we don't warn again today."""
    guard = guard_path_for_project(guard_dir)
    os.makedirs(os.path.dirname(guard), exist_ok=True)
    with open(guard, "w", encoding="utf-8") as f:
        f.write("")


def main():
    """Check token expiry and warn if within WARN_DAYS. Returns exit code."""
    expires_str = os.environ.get("GH_TOKEN_EXPIRES") or read_expires_from_env_file()
    if not expires_str:
        return 0

    try:
        expires = datetime.date.fromisoformat(expires_str)
    except ValueError:
        return 2

    today = datetime.date.today()
    remaining = (expires - today).days

    if remaining > WARN_DAYS:
        return 0

    if already_warned_today():
        return 0

    if remaining <= 0:
        print(
            f"⚠ GH_TOKEN EXPIRED on {expires_str}! Run create-repo-pat.py to renew.",
            file=sys.stderr,
        )
        mark_warned_today()
        return 1

    suffix = "s" if remaining != 1 else ""
    print(
        f"⚠ GH_TOKEN expires on {expires_str}"
        f" ({remaining} day{suffix} remaining)."
        " Run create-repo-pat.py to renew.",
        file=sys.stderr,
    )
    mark_warned_today()
    return 0


if __name__ == "__main__":
    sys.exit(main())
