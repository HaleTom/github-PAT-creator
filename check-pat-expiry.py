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
                return stripped.split("=", 1)[1].strip()
    return None


def guard_path_for_project():
    project = os.path.basename(os.getcwd())
    today = datetime.date.today().isoformat()
    return os.path.join(GUARD_DIR, f"{project}-{today}")


def already_warned_today():
    return os.path.isfile(guard_path_for_project())


def mark_warned_today():
    os.makedirs(GUARD_DIR, exist_ok=True)
    with open(guard_path_for_project(), "w") as f:
        f.write("")


def main():
    expires_str = os.environ.get("GH_TOKEN_EXPIRES") or read_expires_from_env_file()
    if not expires_str:
        sys.exit(0)

    try:
        expires = datetime.date.fromisoformat(expires_str)
    except ValueError:
        sys.exit(0)

    today = datetime.date.today()
    remaining = (expires - today).days

    if remaining > WARN_DAYS:
        sys.exit(0)

    if already_warned_today():
        sys.exit(0)

    if remaining <= 0:
        print(f"⚠ GH_TOKEN EXPIRED on {expires_str}! Run create-repo-pat.py to renew.", file=sys.stderr)
    else:
        print(f"⚠ GH_TOKEN expires on {expires_str} ({remaining} day{'s' if remaining != 1 else ''} remaining). Run create-repo-pat.py to renew.", file=sys.stderr)

    mark_warned_today()


if __name__ == "__main__":
    main()
