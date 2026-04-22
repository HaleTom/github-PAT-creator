# github-PAT-creator

Create a fine-grained GitHub Personal Access Token scoped to a single fork repo, with the correct minimal permissions for contributing.

## Why

Fine-grained PATs can only be created through GitHub's web UI — there's no API. This script pre-fills the PAT creation URL with the right repo ID and permissions, opens it in your browser, and saves the resulting token where [mise](https://mise.jdx.dev/) auto-loads it.

Classic PATs cannot be scoped to a single repo. Fine-grained PATs can, but require a numeric repository ID and manual permission selection. This tool automates all of that.

## Requirements

- [gh CLI](https://cli.github.com/) — authenticated (`gh auth login`)
- [mise](https://mise.jdx.dev/) — for environment variable auto-loading
- Python 3.9+

## Quick Start

```bash
# Create a PAT for contributing to cli/cli
./create-repo-pat.py cli/cli

# Dry run — print the URL without opening a browser
./create-repo-pat.py -n cli/cli

# Custom expiry (7–365 days, default 365)
./create-repo-pat.py -x 90 cli/cli
```

The script will:

1. **Fork** the upstream repo (if you don't have a fork yet)
2. **Open** GitHub's PAT creation page pre-filled with:
   - The fork's numeric repository ID
   - Minimal read/write permissions for contributing
3. **Wait** for you to paste the generated token
4. **Save** the token to `.env` (gitignored, loaded by mise)
5. **Update** `mise.toml` to load `.env` and auto-run expiry checks
6. **Configure** git remote URL with the token (HTTPS only — SSH is skipped)

## Permissions

The fine-grained PAT is created with these repository-level permissions:

| Permission | Access | Rationale |
|---|---|---|
| Contents | read+write | Git push/pull to fork |
| Pull requests | read+write | Create/update PRs |
| Issues | read+write | Create/comment on issues |
| Workflows | read+write | Trigger/re-run CI on fork |
| Discussions | read+write | Participate in upstream discussions |
| Commit statuses | read-only | Read CI status on PRs |
| Metadata | read-only | Mandatory (always included) |

## Options

```
usage: create-repo-pat.py [-h] [-x DAYS] [-n] [-f] [-r] [-v] repo

positional arguments:
  repo                   upstream-owner/repo to create a PAT for

options:
  -x, --expiry DAYS     token expiration in days (7–365, default: 365)
  -n, --dry-run         print the PAT creation URL without opening browser
  -f, --no-fork         skip forking — assume fork already exists
  -r, --no-remote       skip git remote configuration
  -v, --no-verify       skip token verification after creation
```

## Token Expiry Warnings

`check-pat-expiry.py` warns when your token is within 14 days of expiry. It:

- Reads `GH_TOKEN_EXPIRES` from the environment or `.env` file
- Warns once per day per project (guard files in `~/.cache/pat-expiry-warned/`)
- Outputs to stderr so it doesn't interfere with pipes

### Automatic expiry checks

`create-repo-pat.py` adds this to your project's `mise.toml`:

```toml
[hooks]
cd = "check-pat-expiry"
```

Mise runs the check automatically when you `cd` into the project. No shell profile changes needed.

### Install for non-mise projects

```bash
./install-check-pat-expiry.sh
```

This copies `check-pat-expiry` to `~/.local/bin`. You can then call it manually or add it to any hook system.

### Manual check

```bash
check-pat-expiry
```

## File Structure

```
your-project/
├── .env                  # GH_TOKEN, GITHUB_TOKEN, GH_TOKEN_EXPIRES (gitignored)
├── .gitignore            # .env added automatically
├── mise.toml             # [env] _.file = ".env" + [hooks] cd = "check-pat-expiry"
└── ...
```

## Security Notes

- Tokens are stored in `.env` (plaintext, gitignored). Any process running as your user can read it.
- For HTTPS git remotes, the token is embedded in the remote URL stored in `.git/config`. Use `git remote -v` cautiously.
- Token verification uses the `GH_TOKEN` environment variable rather than a CLI header, avoiding exposure in `/proc`.
- SSH remotes are left unchanged — they don't need the token in the URL.

## Development

```bash
# Run tests
python -m pytest test_pat_creator.py -v

# Or with unittest
python -m unittest test_pat_creator -v
```

Tests use only stdlib (`unittest`, `unittest.mock`) — no external dependencies. All `gh`/`git` subprocess calls and filesystem operations are mocked.

## License

MIT
