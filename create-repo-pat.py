#!/usr/bin/env python3
"""Create a fine-grained GitHub PAT scoped to a single fork repo."""

import argparse
import datetime
import json
import os
import subprocess
import sys
import urllib.parse
import webbrowser


def parse_args(argv=None):
    """Parse and validate command-line arguments."""
    p = argparse.ArgumentParser(
        description="Create a fine-grained GitHub PAT scoped to a single fork repo",
    )
    p.add_argument("repo", help="upstream-owner/repo or GitHub URL to create a PAT for")
    p.add_argument(
        "-x",
        "--expiry",
        type=int,
        default=365,
        metavar="DAYS",
        help="token expiration in days (default: 365)",
    )
    p.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="print the PAT creation URL without opening browser",
    )
    p.add_argument(
        "-f",
        "--no-fork",
        action="store_true",
        help="skip forking — assume fork already exists",
    )
    p.add_argument(
        "-r",
        "--no-remote",
        action="store_true",
        help="skip git remote configuration",
    )
    p.add_argument(
        "-v",
        "--no-verify",
        action="store_true",
        help="skip token verification after creation",
    )
    args = p.parse_args(argv)
    args.repo = _resolve_repo(args.repo, p)
    if args.expiry < 7 or args.expiry > 365:
        p.error(f"expiry must be between 7 and 365 days, got: {args.expiry}")
    return args


def _resolve_repo(raw, parser):
    if "/" not in raw:
        parser.error(f"repo must be in owner/name format or a GitHub URL, got: {raw}")
    if not raw.startswith("http://") and not raw.startswith("https://"):
        if raw.count("/") != 1:
            parser.error(f"repo must be in owner/name format, got: {raw}")
        return raw
    parsed = urllib.parse.urlparse(raw)
    parts = [seg for seg in parsed.path.split("/") if seg]
    if len(parts) < 2:
        parser.error(f"cannot extract owner/repo from URL: {raw}")
    return f"{parts[0]}/{parts[1]}"


def _gh(*args):
    r = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed:\n{r.stderr.strip()}")
    return r.stdout.strip()


def _gh_api(endpoint):
    out = _gh("api", endpoint)
    return json.loads(out)


def check_gh_available():
    """Verify gh CLI is installed and authenticated."""
    try:
        _gh("api", "/user")
    except FileNotFoundError:
        print(
            "Error: 'gh' CLI not found. Install it from https://cli.github.com/",
            file=sys.stderr,
        )
        sys.exit(1)
    except RuntimeError:
        print("Error: 'gh' not authenticated. Run: gh auth login", file=sys.stderr)
        sys.exit(1)


def get_authenticated_user():
    """Return the login name of the authenticated GitHub user."""
    data = _gh_api("/user")
    return data["login"]


def fork_repo(upstream_owner, repo):
    """Fork an upstream repo, handling the already-exists case gracefully."""
    out = _gh("repo", "fork", f"{upstream_owner}/{repo}", "--clone=false")
    if "already exists" in out.lower():
        print(f"Fork of {upstream_owner}/{repo} already exists")
    else:
        print(f"Forked {upstream_owner}/{repo}")


def get_repo_id(owner, repo):
    """Look up the numeric repository ID via the GitHub API."""
    data = _gh_api(f"/repos/{owner}/{repo}")
    return data["id"]


def build_pat_url(fork_owner, repo_name, repo_id, upstream_owner, expiry_days):
    """Build the fine-grained PAT creation URL with permissions pre-filled."""
    params = {
        "name": f"repo-pat:{fork_owner}/{repo_name}",
        "description": f"Fine-grained PAT for {upstream_owner}/{repo_name} contributions",
        "expiration": expiry_days,
        "repository_ids[]": repo_id,
        "repository_permissions[contents]": "write",
        "repository_permissions[pull_requests]": "write",
        "repository_permissions[issues]": "write",
        "repository_permissions[workflows]": "write",
        "repository_permissions[discussions]": "write",
        "repository_permissions[commit_statuses]": "read",
    }
    qs = urllib.parse.urlencode(params, doseq=True)
    return f"https://github.com/settings/personal-access-tokens/new?{qs}"


def open_in_browser(url):
    """Open a URL in the user's default browser."""
    if webbrowser.open(url):
        print("Opened browser for token creation.")
    else:
        print(f"Could not open browser. Open this URL manually:\n\n{url}\n")


def get_token_from_user():
    """Prompt the user to paste the generated token."""
    for _attempt in range(2):
        try:
            token = input("Paste the generated token: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(1)
        if token:
            return token
        print("Token cannot be empty.", file=sys.stderr)
    print("Aborting: no token provided.", file=sys.stderr)
    sys.exit(1)


def verify_token(token):
    """Verify the token works by calling the GitHub API with it."""
    try:
        env = {**os.environ, "GH_TOKEN": token}
        r = subprocess.run(
            ["gh", "api", "/user"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        if r.returncode == 0:
            data = json.loads(r.stdout)
            print(f"Token verified — authenticated as {data.get('login', 'unknown')}")
            return True
        print(
            "Warning: token verification failed (may need a moment to propagate).",
            file=sys.stderr,
        )
        return False
    except (OSError, json.JSONDecodeError):
        print("Warning: token verification failed.", file=sys.stderr)
        return False


def _read_env_file(path):
    """Read lines from an env file, returning empty list if not found."""
    lines = []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        pass
    return lines


def write_dot_env(token, env_path, expiry_date):
    """Write/update GH_TOKEN, GITHUB_TOKEN, and GH_TOKEN_EXPIRES in a .env file."""
    lines = _read_env_file(env_path)
    keys_to_set = {
        "GH_TOKEN": token,
        "GITHUB_TOKEN": token,
        "GH_TOKEN_EXPIRES": expiry_date,
    }
    set_keys = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            key = stripped.split("=", 1)[0].strip()
            if key in keys_to_set:
                new_lines.append(f"{key}={keys_to_set[key]}")
                set_keys.add(key)
                continue
        new_lines.append(line)
    for key, value in keys_to_set.items():
        if key not in set_keys:
            new_lines.append(f"{key}={value}")
    with open(env_path, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + "\n")
    print(f"Written {env_path}")


def ensure_mise_toml(mise_path):
    """Ensure mise.toml has [env] _.file and [hooks] cd entries."""
    content = ""
    if os.path.exists(mise_path):
        with open(mise_path, encoding="utf-8") as f:
            content = f.read()
    additions = []
    if '_.file = ".env"' not in content:
        additions.append('[env]\n_.file = ".env"\n')
    if 'cd = "check-pat-expiry"' not in content:
        additions.append('[hooks]\ncd = "check-pat-expiry"\n')
    if not additions:
        return
    if content and not content.endswith("\n"):
        content += "\n"
    content += "".join(additions)
    with open(mise_path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Updated {mise_path}")


def ensure_gitignore(gitignore_path):
    """Ensure .env is listed in the .gitignore file."""
    lines = []
    if os.path.exists(gitignore_path):
        with open(gitignore_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    if any(line.strip() == ".env" for line in lines):
        return
    with open(gitignore_path, "a", encoding="utf-8") as f:
        if lines and lines[-1] != "":
            f.write("\n")
        f.write(".env\n")
    print(f"Updated {gitignore_path}")


def configure_git_remote(fork_owner, repo_name, token):
    """Configure git origin remote URL with the PAT for HTTPS repos."""
    if not os.path.isdir(".git"):
        print("Not a git repo — skipping remote configuration.")
        return
    try:
        r = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0:
            print("No 'origin' remote found — skipping remote configuration.")
            return
        current_url = r.stdout.strip()
    except FileNotFoundError:
        print("git not found — skipping remote configuration.")
        return
    if current_url.startswith("git@github.com:"):
        print("Origin uses SSH — skipping remote configuration (SSH doesn't need token in URL).")
        return
    new_url = f"https://x-access-token:{token}@github.com/{fork_owner}/{repo_name}.git"
    subprocess.run(["git", "remote", "set-url", "origin", new_url], check=True)
    print("Updated origin remote URL with token.")


def main():
    """Orchestrate the PAT creation workflow."""
    args = parse_args()
    check_gh_available()

    upstream_owner, repo_name = args.repo.split("/", 1)
    username = get_authenticated_user()
    print(f"Authenticated as {username}")

    if not args.no_fork:
        fork_repo(upstream_owner, repo_name)

    repo_id = get_repo_id(username, repo_name)
    print(f"Fork repo ID: {repo_id}")

    url = build_pat_url(username, repo_name, repo_id, upstream_owner, args.expiry)

    if args.dry_run:
        print(f"\nPAT creation URL:\n{url}\n")
        print(f"Expiry: {args.expiry} days from creation")
        sys.exit(0)

    open_in_browser(url)

    token = get_token_from_user()

    if not args.no_verify:
        verify_token(token)

    today = datetime.date.today()
    expiry_date = (today + datetime.timedelta(days=args.expiry)).isoformat()

    env_path = os.path.join(os.getcwd(), ".env")
    mise_path = os.path.join(os.getcwd(), "mise.toml")
    gitignore_path = os.path.join(os.getcwd(), ".gitignore")

    write_dot_env(token, env_path, expiry_date)
    ensure_mise_toml(mise_path)
    ensure_gitignore(gitignore_path)

    if not args.no_remote:
        configure_git_remote(username, repo_name, token)

    print(f"\nDone! Token expires: {expiry_date}")
    print(f"  Fork: https://github.com/{username}/{repo_name}")
    print(f"  Env file: {env_path}")


if __name__ == "__main__":
    main()
