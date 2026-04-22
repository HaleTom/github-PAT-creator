# Tasks: GitHub Repo-PAT Creator

## Task 1: Scaffold and argument parsing

Create `create-repo-pat.py` with:
- Shebang `#!/usr/bin/env python3`
- `argparse` setup with positional `repo` arg and all options: `-x/--expiry`, `-n/--dry-run`, `-f/--no-fork`, `-r/--no-remote`, `-v/--no-verify`, `-h/--help`
- Default expiry = 365 days
- Validate expiry range: 7–365 days (GitHub's supported range for fine-grained PATs)
- Validate repo arg format (`owner/name` with exactly one `/`)
- Print parsed config on `--dry-run` for debugging, then exit
- Main function entry point with `if __name__ == "__main__"`

**Estimated effort**: 30 min

## Task 2: GitHub helper functions

Implement helper functions using `subprocess.run` to call `gh`:
- `get_authenticated_user() → str` — calls `gh api /user`, returns login
- `get_repo_id(owner, repo) → int` — calls `gh api /repos/{owner}/{repo}`, returns `.id`
- `fork_repo(upstream_owner, repo) → None` — calls `gh repo fork`, prints result; detects already-forked case (case-insensitive "already exists" in output)
- `check_gh_available() → None` — verify `gh` is installed and authenticated; exits with error message on failure
- All helpers wrap subprocess errors as `RuntimeError`

**Estimated effort**: 45 min

## Task 3: PAT URL builder

Implement `build_pat_url(fork_owner, repo_name, repo_id, upstream_owner, expiry_days) → str`:
- Build the full GitHub fine-grained PAT creation URL per the design
- URL-encode all query parameters using `urllib.parse.urlencode`
- Permissions map: contents=write, pull_requests=write, issues=write, workflows=write, discussions=write, commit_statuses=read
- Token name: `repo-pat:{fork-owner}/{repo}`
- Description: `Fine-grained PAT for {upstream-owner}/{repo} contributions`
- `repository_ids[]` = numeric repo ID

**Estimated effort**: 30 min

## Task 4: Browser open and token input

Implement:
- `open_in_browser(url)` — uses `webbrowser.open(url)`, with fallback message if no browser detected
- In `--dry-run` mode: print the URL and exit
- `get_token_from_user() → str` — prompt "Paste the generated token: ", read from stdin, strip whitespace, validate non-empty, re-prompt once on empty input

**Estimated effort**: 20 min

## Task 5: Token verification

Implement `verify_token(token) → bool`:
- Call `gh api /user` with `GH_TOKEN` set in the subprocess environment (avoids token leaking via `/proc` cmdline)
- If successful, print confirmation with username
- If failed, warn but don't abort (propagation delay possible)
- Skip entirely if `--no-verify`

**Estimated effort**: 15 min

## Task 6: Configuration file writer

Implement:
- `write_dot_env(token, env_path, expiry_date)` — write/update `GH_TOKEN`, `GITHUB_TOKEN`, and `GH_TOKEN_EXPIRES` in `.env`; preserve other entries; create file if missing; `expiry_date` passed as argument (ISO date string)
- `ensure_mise_toml(mise_path)` — ensure `[env] _.file = ".env"` and `[hooks] cd = "check-pat-expiry"` exist in `mise.toml`; don't duplicate if already present
- `ensure_gitignore(gitignore_path)` — ensure `.env` is in `.gitignore`; create file if missing; don't duplicate
- `_read_env_file(path)` — helper to read `.env` lines; uses try/except FileNotFoundError to avoid TOCTOU race

**Estimated effort**: 45 min

## Task 7: Git remote configuration

Implement `configure_git_remote(fork_owner, repo_name, token)`:
- Only if `--no-remote` is not set
- Only if current directory is a git repo (check for `.git/`)
- Get current origin URL via `git remote get-url origin`
- If origin uses SSH (`git@github.com:`), skip with info message
- Set origin to `https://x-access-token:{token}@github.com/{fork-owner}/{repo}.git`
- Use `git remote set-url origin <url>`

**Estimated effort**: 20 min

## Task 8: Main workflow orchestration

Wire all pieces together in `main()`:
1. Check `gh` availability
2. Parse repo arg → split into upstream_owner, repo_name
3. Fork repo (unless `--no-fork`)
4. Resolve authenticated user and fork repo ID
5. Build PAT URL
6. Open browser (or print URL if `--dry-run`)
7. Accept pasted token
8. Verify token (unless `--no-verify`)
9. Write `.env`, `mise.toml`, `.gitignore`
10. Configure git remote (unless `--no-remote`)
11. Print summary: fork URL, environment file path, token expiry

Handle `KeyboardInterrupt` gracefully (clean exit on Ctrl+C during token prompt).

**Estimated effort**: 30 min

## Task 9: Expiry check script

Create `check-pat-expiry.py`:
- Shebang `#!/usr/bin/env python3`
- Read `GH_TOKEN_EXPIRES` from `.env` in CWD (or `GH_TOKEN_EXPIRES` env var if set)
- Parse the ISO date, compare with today
- If within 14 days (inclusive), print warning: `⚠ GH_TOKEN expires on {date} ({N} days remaining). Run create-repo-pat.py to renew.`
- Once-per-day per-project guard: check `$XDG_CACHE_HOME/pat-expiry-warned/{project}-{today}` (default `~/.cache/pat-expiry-warned/`) — if exists, skip; else warn and create it; project = basename of CWD
- Returns exit code explicitly: 0 = nominal/warning, 1 = token expired, 2 = unparseable date
- If `GH_TOKEN_EXPIRES` missing or unparseable, return exit code 2
- If `GH_TOKEN_EXPIRES=` with empty value in `.env`, treat as missing (return None)
- Auto-run via mise's native `[hooks] cd` feature (no shell profile hacking)

**Estimated effort**: 20 min

## Task 10: Install script

Create `install-check-pat-expiry.sh`:
- Copies `check-pat-expiry.py` to `~/.local/bin/check-pat-expiry` (no `.py` extension)
- Makes it executable
- Checks if `~/.local/bin` is on PATH
- No shell profile modifications needed (mise handles auto-run)

**Estimated effort**: 10 min

## Task 11: Manual testing

Test the complete workflow:
- Dry-run mode with a real repo
- Verify URL structure and all permissions
- Test with an actual repo (fork + token creation)
- Verify `.env`, `mise.toml`, `.gitignore` contents
- Verify `mise` loads the variables (`mise env`)
- Verify git remote is configured correctly
- Test `--no-fork`, `--no-remote`, `--no-verify` flags

**Estimated effort**: 30 min
