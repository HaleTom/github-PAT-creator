#!/usr/bin/env python3
"""Warn if GH_TOKEN is within 14 days of expiry. Warns once per day per project."""

import datetime
import os
import sys


WARN_DAYS = 14
GUARD_DIR = os.path.join(os.path.expanduser("~"), ".cache", "pat-expiry-warned")


def read_expires_from_env_file():
    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.isfile(env_path):
        return None
    with open(env_path) as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("GH_TOKEN_EXPIRES="):
                val = stripped.split("=", 1)[1].strip()
                return val if val else None
    return None


def guard_path_for_project():
    project = os.path.basename(os.getcwd())
    today = datetime.date.today().isoformat()
    return os.path.join(GUARD_DIR, f"{project}-{today}")


def already_warned_today():
    return os.path.isfile(guard_path_for_project())


def mark_warned_today():
    guard = guard_path_for_project()
    os.makedirs(os.path.dirname(guard), exist_ok=True)
    with open(guard, "w") as f:
        f.write("")


def main():
    expires_str = os.environ.get("GH_TOKEN_EXPIRES") or read_expires_from_env_file()
    if not expires_str:
        return

    try:
        expires = datetime.date.fromisoformat(expires_str)
    except ValueError:
        return

    today = datetime.date.today()
    remaining = (expires - today).days

    if remaining > WARN_DAYS:
        return

    if already_warned_today():
        return

    if remaining <= 0:
        print(f"⚠ GH_TOKEN EXPIRED on {expires_str}! Run create-repo-pat.py to renew.", file=sys.stderr)
    else:
        print(f"⚠ GH_TOKEN expires on {expires_str} ({remaining} day{'s' if remaining != 1 else ''} remaining). Run create-repo-pat.py to renew.", file=sys.stderr)

    mark_warned_today()


if __name__ == "__main__":
    main()
