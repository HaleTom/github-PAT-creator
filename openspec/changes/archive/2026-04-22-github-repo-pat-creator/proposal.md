# GitHub Repo-PAT Creator

## Problem

Contributing to open-source projects on GitHub requires a fine-grained Personal Access Token scoped to a single fork repo. Creating one manually through GitHub's UI requires navigating multiple pages, selecting the correct repository, and ticking 7+ permission checkboxes — error-prone and tedious, especially across many repos.

Classic PATs cannot be scoped to a single repository (their coarsest scope is `repo` = all repos). Fine-grained PATs support per-repo scoping, but GitHub deprecated the `POST /authorizations` API, so they can't be created programmatically either.

## Proposed Solution

A single-file Python script (`create-repo-pat.py`) that automates the entire workflow:

1. Given an `upstream-owner/repo`, fork it (if needed) using `gh repo fork`
2. Look up the fork's numeric repo ID (required by GitHub's URL template)
3. Build a fine-grained PAT creation URL with permissions and repo ID pre-filled
4. Open the URL in the user's browser — they click "Generate token" and paste it back
5. Verify the token works via the GitHub API
6. Write `GH_TOKEN` and `GITHUB_TOKEN` to `.env`, ensure `mise.toml` and `.gitignore` are set up
7. Optionally configure the git remote with the embedded token for HTTPS push
8. Record the token expiry date in `.env` for tracking
9. A companion script (`check-pat-expiry.py`) warns once per day per project when the token is within 14 days of expiry; uses XDG-compliant guard paths and proper exit codes (0=ok, 1=expired, 2=bad config)
10. Auto-run via mise's native `[hooks] cd` feature; install script copies `check-pat-expiry` to `~/.local/bin`

No pip dependencies — stdlib only. Uses `gh` CLI for API calls.

## Non-goals

- Supporting classic PATs
- GitHub Enterprise support
- Interactive permission selection (the permission set is fixed and minimal)- Automatic token rotation
