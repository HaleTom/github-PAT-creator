# Design: GitHub Repo-PAT Creator

## Architecture

Single-file Python script: `create-repo-pat.py`. No packages, no pip installs, stdlib only. Delegates all GitHub API calls to the `gh` CLI (assumed pre-installed and authenticated).

## CLI Interface

```
python create-repo-pat.py <upstream-owner>/<repo> [options]

Options:
  -x, --expiry DAYS       Token expiration in days (default: 365)
  -n, --dry-run           Print the PAT creation URL without opening browser
  -f, --no-fork           Skip forking — assume fork already exists
  -r, --no-remote         Skip git remote configuration
  -v, --no-verify         Skip token verification after creation
  -h, --help              Show help message
```

## Permissions

Fine-grained PAT, repository-level only. The URL template uses the `repository_permissions` query parameter.

| Permission | Access | URL value | Rationale |
|---|---|---|---|
| Contents | read+write | `contents=write` | Git push/pull to fork |
| Pull requests | read+write | `pull_requests=write` | Create/update PRs |
| Issues | read+write | `issues=write` | Create/comment on issues |
| Workflows | read+write | `workflows=write` | Trigger/re-run CI on fork |
| Discussions | read+write | `discussions=write` | Participate in upstream discussions |
| Commit statuses | read-only | `commit_statuses=read` | Read CI status on PRs |
| Metadata | read-only | (default, not settable) | Mandatory |

Write access implies read, so we only specify the write level for the first five.

## Workflow Steps

### 1. Parse arguments

Use `argparse`. Positional arg: `upstream-owner/repo`. Options as listed above.

### 2. Fork the repo

- If `--no-fork` is set, skip
- Run `gh repo fork <upstream-owner>/<repo> --clone=false`
- If fork already exists, `gh` prints a message — detect and continue
- Does NOT require the Administration permission on the PAT (forking via `gh` uses OAuth, not the PAT)

### 3. Look up fork repo ID

- `gh api /repos/{authenticated-user}/{repo-name}` → extract `.id` (numeric)
- The authenticated user is obtained via `gh api /user` → `.login`
- This numeric ID is required by the PAT URL template's `repository_ids[]` parameter

### 4. Build the PAT creation URL

Template:
```
https://github.com/settings/personal-access-tokens/new?name=repo-pat:{fork-owner}/{repo}&description=Fine-grained+PAT+for+{upstream-owner}/{repo}+contributions&expiration={expiry-days}&repository_ids[]={repo-id}&repository_permissions[contents]=write&repository_permissions[pull_requests]=write&repository_permissions[issues]=write&repository_permissions[workflows]=write&repository_permissions[discussions]=write&repository_permissions[commit_statuses]=read
```

All values are URL-encoded. The `name` and `description` include repo context for traceability.

### 5. Open browser / dry-run

- Default: `webbrowser.open(url)`
- `--dry-run`: print the URL and exit

### 6. Accept pasted token

- Prompt: "Paste the generated token: "
- Read from stdin, strip whitespace
- Validate non-empty

### 7. Verify token

- If `--no-verify` is set, skip
- `gh api /user -H "Authorization: Bearer <token>"` — should return user info
- If it fails, warn but continue (token may have propagation delay)

### 8. Write configuration files

**`.env`** (gitignored, contains secrets):
```
GH_TOKEN=<token>
GITHUB_TOKEN=<token>
GH_TOKEN_EXPIRES=2027-04-22
```

**`mise.toml`** (committed, no secrets):
```toml
[env]
_.file = ".env"
```

Only write/append — don't overwrite existing entries. If `GH_TOKEN` already exists in `.env`, update it. If `mise.toml` already has `[env] _.file = ".env"`, skip.

**`.gitignore`**: ensure `.env` is listed. Create file if needed, append if not present.

### 9. Configure git remote (optional)

- If `--no-remote` is set, skip
- Only if the current directory is a git repo
- Check if remote `origin` uses HTTPS — if SSH, skip (SSH doesn't need token in URL)
- Set origin URL to `https://x-access-token:{token}@github.com/{fork-owner}/{repo}.git`

## Error Handling

- `gh` not found → clear error message
- `gh` not authenticated → guide user to run `gh auth login`
- Fork fails → report the error from `gh`
- Token paste is empty → re-prompt once, then abort
- `.env` write fails → report path and suggest manual creation

## Expiry Tracking

### Storage

The token's expiry date is recorded alongside the token in `.env`:

```
GH_TOKEN=<token>
GITHUB_TOKEN=<token>
GH_TOKEN_EXPIRES=2027-04-22
```

`GH_TOKEN_EXPIRES` is an ISO date (`YYYY-MM-DD`) calculated as `today + expiry_days` at token creation time.

### Warning Mechanism

A companion script `check-pat-expiry.py` is designed to be called from shell startup (`.bashrc`, `.zshrc`) or `mise` tasks:

- Reads `GH_TOKEN_EXPIRES` from `.env`
- If the date is within 14 days of today (inclusive), prints a warning to stderr
- Uses a once-per-day guard file: `~/.cache/pat-expiry-warned/<date>`
  - If the guard file exists for today, skip the warning (already warned today)
  - If not, print the warning and create the guard file
- Exit 0 always (never blocks shell startup)
- If `GH_TOKEN_EXPIRES` is missing or unparseable, silently skip

Integration with `mise.toml`:
```toml
[tasks.check-pat]
run = "python3 check-pat-expiry.py"
```

The script can also be run standalone: `python3 check-pat-expiry.py`

## Environment Variables

| Variable | Consumer | Purpose |
|---|---|---|
| `GH_TOKEN` | `gh` CLI | Highest precedence token for `gh` commands |
| `GITHUB_TOKEN` | GitHub MCP servers, community tools | Standard env var for GitHub API auth |
| `GH_TOKEN_EXPIRES` | `check-pat-expiry.py` | ISO date when the token expires |
