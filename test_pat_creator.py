#!/usr/bin/env python3
"""Tests for create-repo-pat.py and check-pat-expiry.py.

Uses only unittest (stdlib). Mocks subprocess calls to gh/git and
filesystem operations so tests run without network access or real repos.
"""

import datetime
import importlib
import io
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(__file__))

create_repo_pat = importlib.import_module("create-repo-pat")
check_pat_expiry = importlib.import_module("check-pat-expiry")

crp = create_repo_pat
cpe = check_pat_expiry


class TestParseArgs(unittest.TestCase):
    def test_basic_repo_arg(self):
        args = crp.parse_args(["owner/repo"])
        self.assertEqual(args.repo, "owner/repo")
        self.assertEqual(args.expiry, 365)
        self.assertFalse(args.dry_run)
        self.assertFalse(args.no_fork)
        self.assertFalse(args.no_remote)
        self.assertFalse(args.no_verify)

    def test_custom_expiry_short(self):
        args = crp.parse_args(["owner/repo", "-x", "30"])
        self.assertEqual(args.expiry, 30)

    def test_custom_expiry_long(self):
        args = crp.parse_args(["owner/repo", "--expiry", "90"])
        self.assertEqual(args.expiry, 90)

    def test_all_flags(self):
        args = crp.parse_args(["owner/repo", "-n", "-f", "-r", "-v"])
        self.assertTrue(args.dry_run)
        self.assertTrue(args.no_fork)
        self.assertTrue(args.no_remote)
        self.assertTrue(args.no_verify)

    def test_invalid_repo_no_slash(self):
        with self.assertRaises(SystemExit):
            crp.parse_args(["noleporepo"])

    def test_invalid_repo_multiple_slashes(self):
        with self.assertRaises(SystemExit):
            crp.parse_args(["a/b/c"])

    def test_repo_with_hyphens_and_dots(self):
        args = crp.parse_args(["my-org/my.repo-v2"])
        self.assertEqual(args.repo, "my-org/my.repo-v2")

    def test_repo_with_underscores(self):
        args = crp.parse_args(["my_org/my_repo"])
        self.assertEqual(args.repo, "my_org/my_repo")

    def test_github_repo_url(self):
        args = crp.parse_args(["https://github.com/owner/repo"])
        self.assertEqual(args.repo, "owner/repo")

    def test_github_pr_url(self):
        args = crp.parse_args(["https://github.com/owner/repo/pull/998"])
        self.assertEqual(args.repo, "owner/repo")

    def test_github_issue_url(self):
        args = crp.parse_args(["https://github.com/owner/repo/issues/123"])
        self.assertEqual(args.repo, "owner/repo")

    def test_github_url_with_fragment(self):
        args = crp.parse_args(
            ["https://github.com/abhigyanpatwari/GitNexus/pull/998#issuecomment-4293540781"]
        )
        self.assertEqual(args.repo, "abhigyanpatwari/GitNexus")

    def test_github_commit_url(self):
        args = crp.parse_args(["https://github.com/owner/repo/commit/abc123"])
        self.assertEqual(args.repo, "owner/repo")

    def test_http_url(self):
        args = crp.parse_args(["http://github.com/owner/repo"])
        self.assertEqual(args.repo, "owner/repo")

    def test_github_url_trailing_slash(self):
        args = crp.parse_args(["https://github.com/owner/repo/"])
        self.assertEqual(args.repo, "owner/repo")

    def test_invalid_url_no_repo(self):
        with self.assertRaises(SystemExit):
            crp.parse_args(["https://github.com/"])

    def test_url_takes_precedence_over_owner_name_format(self):
        args = crp.parse_args(["https://github.com/upstream/project/pull/1"])
        self.assertEqual(args.repo, "upstream/project")

    def test_expiry_too_low(self):
        with self.assertRaises(SystemExit):
            crp.parse_args(["owner/repo", "-x", "6"])

    def test_expiry_too_high(self):
        with self.assertRaises(SystemExit):
            crp.parse_args(["owner/repo", "-x", "366"])

    def test_expiry_boundary_low(self):
        args = crp.parse_args(["owner/repo", "-x", "7"])
        self.assertEqual(args.expiry, 7)

    def test_expiry_boundary_high(self):
        args = crp.parse_args(["owner/repo", "-x", "365"])
        self.assertEqual(args.expiry, 365)


class TestGhHelper(unittest.TestCase):
    @patch("subprocess.run")
    def test_gh_success(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="output\n")
        result = crp._gh("api", "/user")
        self.assertEqual(result, "output")
        mock_run.assert_called_once_with(
            ["gh", "api", "/user"],
            capture_output=True,
            text=True,
            check=False,
        )

    @patch("subprocess.run")
    def test_gh_failure(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="error msg")
        with self.assertRaises(RuntimeError) as ctx:
            crp._gh("api", "/bad")
        self.assertIn("error msg", str(ctx.exception))

    @patch("subprocess.run")
    def test_gh_api_parses_json(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"login": "testuser", "id": 42}\n',
        )
        result = crp._gh_api("/user")
        self.assertEqual(result, {"login": "testuser", "id": 42})


class TestCheckGhAvailable(unittest.TestCase):
    @patch.object(crp, "_gh")
    def test_available(self, mock_gh):
        mock_gh.return_value = '{"login":"user"}'
        crp.check_gh_available()

    @patch.object(crp, "_gh")
    def test_not_installed(self, mock_gh):
        mock_gh.side_effect = FileNotFoundError()
        with self.assertRaises(SystemExit):
            crp.check_gh_available()

    @patch.object(crp, "_gh")
    def test_not_authenticated(self, mock_gh):
        mock_gh.side_effect = RuntimeError("not authed")
        with self.assertRaises(SystemExit):
            crp.check_gh_available()


class TestGetAuthenticatedUser(unittest.TestCase):
    @patch.object(crp, "_gh_api")
    def test_returns_login(self, mock_api):
        mock_api.return_value = {"login": "alice", "id": 1}
        self.assertEqual(crp.get_authenticated_user(), "alice")


class TestForkRepo(unittest.TestCase):
    @patch.object(crp, "_gh")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_new_fork(self, mock_out, mock_gh):
        mock_gh.return_value = "https://github.com/alice/repo"
        crp.fork_repo("upstream", "repo")
        self.assertIn("Forked upstream/repo", mock_out.getvalue())

    @patch.object(crp, "_gh")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_existing_fork_lowercase(self, mock_out, mock_gh):
        mock_gh.return_value = "alice/repo already exists"
        crp.fork_repo("upstream", "repo")
        self.assertIn("already exists", mock_out.getvalue())

    @patch.object(crp, "_gh")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_existing_fork_mixed_case(self, mock_out, mock_gh):
        mock_gh.return_value = "alice/repo Already Exists"
        crp.fork_repo("upstream", "repo")
        self.assertIn("already exists", mock_out.getvalue())

    @patch.object(crp, "_gh")
    def test_fork_failure_raises(self, mock_gh):
        mock_gh.side_effect = RuntimeError("fork failed")
        with self.assertRaises(RuntimeError):
            crp.fork_repo("upstream", "repo")


class TestGetRepoId(unittest.TestCase):
    @patch.object(crp, "_gh_api")
    def test_returns_numeric_id(self, mock_api):
        mock_api.return_value = {"id": 123456, "name": "repo"}
        self.assertEqual(crp.get_repo_id("alice", "repo"), 123456)


class TestBuildPatUrl(unittest.TestCase):
    def test_url_structure(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 90)
        self.assertTrue(url.startswith("https://github.com/settings/personal-access-tokens/new?"))
        parsed = dict(pair.split("=", 1) for pair in url.split("?", 1)[1].split("&"))
        self.assertIn("repo-pat", parsed.get("name", ""))
        self.assertEqual(parsed["expiration"], "90")
        self.assertIn(
            "12345",
            parsed.get("repository_ids%5B%5D", parsed.get("repository_ids[]", "")),
        )

    def test_all_permissions_present(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 365)
        for perm in [
            "contents",
            "pull_requests",
            "issues",
            "workflows",
            "discussions",
            "commit_statuses",
        ]:
            self.assertIn(perm, url, f"Missing permission: {perm}")

    def test_commit_statuses_is_read(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 365)
        self.assertIn("commit_statuses", url)
        self.assertIn("=read", url)

    def test_write_permissions(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 365)
        for perm in ["contents", "pull_requests", "issues", "workflows", "discussions"]:
            self.assertIn(
                f"repository_permissions%5B{perm}%5D=write",
                url,
                f"{perm} not set to write",
            )

    def test_name_includes_fork_owner(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 365)
        self.assertIn("alice", url)

    def test_description_includes_upstream(self):
        url = crp.build_pat_url("alice", "repo", 12345, "upstream", 365)
        self.assertIn("upstream", url)

    def test_custom_expiry(self):
        url = crp.build_pat_url("a", "r", 1, "u", 7)
        self.assertIn("expiration=7", url)


class TestGetTokenFromUser(unittest.TestCase):
    @patch("builtins.input", return_value="  github_pat_abc123  ")
    def test_strips_whitespace(self, mock_input):
        result = crp.get_token_from_user()
        self.assertEqual(result, "github_pat_abc123")

    @patch("builtins.input", return_value="ghp_validtoken")
    def test_valid_token(self, mock_input):
        result = crp.get_token_from_user()
        self.assertEqual(result, "ghp_validtoken")

    @patch("builtins.input", side_effect=["", "valid_token"])
    @patch("sys.stderr", new_callable=io.StringIO)
    def test_empty_then_valid(self, mock_err, mock_input):
        result = crp.get_token_from_user()
        self.assertEqual(result, "valid_token")
        self.assertIn("cannot be empty", mock_err.getvalue())

    @patch("builtins.input", side_effect=["", ""])
    @patch("sys.stderr", new_callable=io.StringIO)
    def test_two_empties_aborts(self, mock_err, mock_input):
        with self.assertRaises(SystemExit):
            crp.get_token_from_user()
        self.assertIn("Aborting", mock_err.getvalue())

    @patch("builtins.input", side_effect=KeyboardInterrupt())
    def test_keyboard_interrupt(self, mock_input):
        with self.assertRaises(SystemExit):
            crp.get_token_from_user()

    @patch("builtins.input", side_effect=EOFError())
    def test_eof(self, mock_input):
        with self.assertRaises(SystemExit):
            crp.get_token_from_user()


class TestVerifyToken(unittest.TestCase):
    @patch("subprocess.run")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_valid_token(self, mock_out, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"login": "alice"}',
        )
        result = crp.verify_token("valid_token")
        self.assertTrue(result)
        self.assertIn("verified", mock_out.getvalue())
        call_env = mock_run.call_args[1].get("env") or mock_run.call_args.kwargs.get("env")
        self.assertIsNotNone(call_env)
        self.assertEqual(call_env.get("GH_TOKEN"), "valid_token")

    @patch("subprocess.run")
    @patch("sys.stderr", new_callable=io.StringIO)
    def test_invalid_token(self, mock_err, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="bad token")
        result = crp.verify_token("bad_token")
        self.assertFalse(result)
        self.assertIn("Warning", mock_err.getvalue())

    @patch("subprocess.run")
    @patch("sys.stderr", new_callable=io.StringIO)
    def test_exception_during_verify(self, mock_err, mock_run):
        mock_run.side_effect = OSError("something broke")
        result = crp.verify_token("token")
        self.assertFalse(result)
        self.assertIn("Warning", mock_err.getvalue())


class TestWriteDotEnv(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.tmpdir, ".env")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_creates_new_file(self):
        crp.write_dot_env("tok123", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("GH_TOKEN=tok123", content)
        self.assertIn("GITHUB_TOKEN=tok123", content)
        self.assertIn("GH_TOKEN_EXPIRES=2027-04-22", content)

    def test_updates_existing_keys(self):
        with open(self.env_path, "w") as f:
            f.write("GH_TOKEN=old_token\nSOMETHING=else\n")
        crp.write_dot_env("new_token", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("GH_TOKEN=new_token", content)
        self.assertNotIn("old_token", content)
        self.assertIn("SOMETHING=else", content)

    def test_preserves_comments(self):
        with open(self.env_path, "w") as f:
            f.write("# my comment\nGH_TOKEN=old\n")
        crp.write_dot_env("new", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("# my comment", content)

    def test_preserves_empty_lines(self):
        with open(self.env_path, "w") as f:
            f.write("GH_TOKEN=old\n\nOTHER=val\n")
        crp.write_dot_env("new", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("OTHER=val", content)

    def test_adds_missing_keys_to_existing_file(self):
        with open(self.env_path, "w") as f:
            f.write("GH_TOKEN=existing\n")
        crp.write_dot_env("new", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("GITHUB_TOKEN=new", content)
        self.assertIn("GH_TOKEN_EXPIRES=2027-04-22", content)

    def test_handles_equals_in_value(self):
        with open(self.env_path, "w") as f:
            f.write("KEY=val=with=equals\n")
        crp.write_dot_env("tok", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("KEY=val=with=equals", content)

    def test_empty_existing_file(self):
        with open(self.env_path, "w") as f:
            f.write("")
        crp.write_dot_env("tok", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("GH_TOKEN=tok", content)

    def test_does_not_touch_values_with_no_equals(self):
        with open(self.env_path, "w") as f:
            f.write("JUST_A_WORD\nGH_TOKEN=old\n")
        crp.write_dot_env("new", self.env_path, "2027-04-22")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("JUST_A_WORD", content)

    def test_overwrites_all_three_keys(self):
        with open(self.env_path, "w") as f:
            f.write("GH_TOKEN=old1\nGITHUB_TOKEN=old2\nGH_TOKEN_EXPIRES=old3\n")
        crp.write_dot_env("new_tok", self.env_path, "2027-06-01")
        with open(self.env_path) as f:
            content = f.read()
        self.assertIn("GH_TOKEN=new_tok", content)
        self.assertIn("GITHUB_TOKEN=new_tok", content)
        self.assertIn("GH_TOKEN_EXPIRES=2027-06-01", content)
        self.assertNotIn("old1", content)
        self.assertNotIn("old2", content)
        self.assertNotIn("old3", content)


class TestEnsureMiseToml(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.mise_path = os.path.join(self.tmpdir, "mise.toml")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_creates_new_file(self):
        crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertIn("[env]", content)
        self.assertIn('_.file = ".env"', content)

    def test_adds_hooks_entry(self):
        crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertIn("[hooks]", content)
        self.assertIn('cd = "check-pat-expiry"', content)

    def test_appends_both_to_existing(self):
        with open(self.mise_path, "w") as f:
            f.write("[tools]\npython = '3.12'\n")
        crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertIn("[tools]", content)
        self.assertIn('_.file = ".env"', content)
        self.assertIn('cd = "check-pat-expiry"', content)

    def test_skips_if_both_already_present(self):
        with open(self.mise_path, "w") as f:
            f.write('[env]\n_.file = ".env"\n\n[hooks]\ncd = "check-pat-expiry"\n')
        with patch("sys.stdout", new_callable=io.StringIO):
            crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertEqual(content.count('_.file = ".env"'), 1)
        self.assertEqual(content.count('cd = "check-pat-expiry"'), 1)

    def test_adds_hooks_only_if_env_already_present(self):
        with open(self.mise_path, "w") as f:
            f.write('[env]\n_.file = ".env"\n')
        crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertEqual(content.count('_.file = ".env"'), 1)
        self.assertIn('cd = "check-pat-expiry"', content)

    def test_appends_if_file_lacks_trailing_newline(self):
        with open(self.mise_path, "w") as f:
            f.write("[tools]\npython = '3.12'")
        crp.ensure_mise_toml(self.mise_path)
        with open(self.mise_path) as f:
            content = f.read()
        self.assertIn('_.file = ".env"', content)
        self.assertIn('cd = "check-pat-expiry"', content)


class TestEnsureGitignore(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.gi_path = os.path.join(self.tmpdir, ".gitignore")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_creates_new_file(self):
        crp.ensure_gitignore(self.gi_path)
        with open(self.gi_path) as f:
            content = f.read()
        self.assertIn(".env", content)

    def test_appends_to_existing(self):
        with open(self.gi_path, "w") as f:
            f.write("*.pyc\n__pycache__/\n")
        crp.ensure_gitignore(self.gi_path)
        with open(self.gi_path) as f:
            content = f.read()
        self.assertIn("*.pyc", content)
        self.assertIn(".env", content)

    def test_skips_if_already_present(self):
        with open(self.gi_path, "w") as f:
            f.write(".env\n")
        with patch("sys.stdout", new_callable=io.StringIO):
            crp.ensure_gitignore(self.gi_path)
        with open(self.gi_path) as f:
            content = f.read()
        self.assertEqual(content.count(".env"), 1)

    def test_does_not_match_partial(self):
        with open(self.gi_path, "w") as f:
            f.write(".envrc\n")
        crp.ensure_gitignore(self.gi_path)
        with open(self.gi_path) as f:
            lines = f.read().splitlines()
        env_count = sum(1 for line in lines if line.strip() == ".env")
        self.assertEqual(env_count, 1)

    def test_appends_with_newline_separation(self):
        with open(self.gi_path, "w") as f:
            f.write("*.pyc")
        crp.ensure_gitignore(self.gi_path)
        with open(self.gi_path) as f:
            content = f.read()
        self.assertTrue(content.startswith(("*.pyc\n", "*.pyc")))


class TestConfigureGitRemote(unittest.TestCase):
    @patch("subprocess.run")
    @patch("os.path.isdir", return_value=False)
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_not_git_repo(self, mock_out, mock_isdir, mock_run):
        crp.configure_git_remote("alice", "repo", "tok")
        self.assertIn("Not a git repo", mock_out.getvalue())
        mock_run.assert_not_called()

    @patch("subprocess.run")
    @patch("os.path.isdir", return_value=True)
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_no_origin_remote(self, mock_out, mock_isdir, mock_run):
        mock_run.return_value = MagicMock(returncode=128, stdout="", stderr="no origin")
        crp.configure_git_remote("alice", "repo", "tok")
        self.assertIn("No 'origin'", mock_out.getvalue())

    @patch("subprocess.run")
    @patch("os.path.isdir", return_value=True)
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_ssh_remote_skips(self, mock_out, mock_isdir, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="git@github.com:alice/repo.git\n")
        crp.configure_git_remote("alice", "repo", "tok")
        self.assertIn("SSH", mock_out.getvalue())

    @patch("subprocess.run")
    @patch("os.path.isdir", return_value=True)
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_https_remote_sets_url(self, mock_out, mock_isdir, mock_run):
        get_url_result = MagicMock(returncode=0, stdout="https://github.com/alice/repo.git\n")
        set_url_result = MagicMock(returncode=0)
        mock_run.side_effect = [get_url_result, set_url_result]
        crp.configure_git_remote("alice", "repo", "tok")
        self.assertIn("Updated origin", mock_out.getvalue())
        set_url_call = mock_run.call_args_list[1]
        cmd = set_url_call[0][0]
        self.assertEqual(
            cmd,
            [
                "git",
                "remote",
                "set-url",
                "origin",
                "https://x-access-token:tok@github.com/alice/repo.git",
            ],
        )

    @patch("subprocess.run", side_effect=FileNotFoundError)
    @patch("os.path.isdir", return_value=True)
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_git_not_installed(self, mock_out, mock_isdir, mock_run):
        crp.configure_git_remote("alice", "repo", "tok")
        self.assertIn("git not found", mock_out.getvalue())


class TestMainIntegration(unittest.TestCase):
    @patch.object(crp, "configure_git_remote")
    @patch.object(crp, "ensure_gitignore")
    @patch.object(crp, "ensure_mise_toml")
    @patch.object(crp, "write_dot_env")
    @patch.object(crp, "verify_token")
    @patch.object(crp, "get_token_from_user", return_value="ghp_test123")
    @patch.object(crp, "open_in_browser")
    @patch.object(crp, "build_pat_url", return_value="https://github.com/settings/tokens/new?x=y")
    @patch.object(crp, "get_repo_id", return_value=99999)
    @patch.object(crp, "fork_repo")
    @patch.object(crp, "get_authenticated_user", return_value="alice")
    @patch.object(crp, "check_gh_available")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_full_workflow(
        self,
        mock_out,
        mock_check,
        mock_user,
        mock_fork,
        mock_id,
        mock_url,
        mock_browser,
        mock_token,
        mock_verify,
        mock_env,
        mock_mise,
        mock_gi,
        mock_remote,
    ):
        with patch("sys.argv", ["create-repo-pat.py", "upstream/myrepo"]):
            crp.main()
        mock_fork.assert_called_once_with("upstream", "myrepo")
        mock_browser.assert_called_once()
        mock_token.assert_called_once()
        mock_verify.assert_called_once_with("ghp_test123")
        mock_env.assert_called_once()
        mock_remote.assert_called_once()
        self.assertIn("Done!", mock_out.getvalue())

    @patch.object(crp, "check_gh_available")
    @patch.object(crp, "get_authenticated_user", return_value="alice")
    @patch.object(crp, "fork_repo")
    @patch.object(crp, "get_repo_id", return_value=99999)
    @patch.object(crp, "build_pat_url", return_value="https://example.com")
    @patch("sys.stdout", new_callable=io.StringIO)
    def test_dry_run_exits_early(
        self, mock_out, mock_url, mock_id, mock_fork, mock_user, mock_check
    ):
        with patch("sys.argv", ["create-repo-pat.py", "upstream/myrepo", "-n"]):
            with self.assertRaises(SystemExit) as ctx:
                crp.main()
            self.assertEqual(ctx.exception.code, 0)
        self.assertIn("PAT creation URL", mock_out.getvalue())

    @patch.object(crp, "configure_git_remote")
    @patch.object(crp, "ensure_gitignore")
    @patch.object(crp, "ensure_mise_toml")
    @patch.object(crp, "write_dot_env")
    @patch.object(crp, "fork_repo")
    @patch.object(crp, "get_token_from_user", return_value="tok")
    @patch.object(crp, "open_in_browser")
    @patch.object(crp, "build_pat_url", return_value="url")
    @patch.object(crp, "get_repo_id", return_value=1)
    @patch.object(crp, "get_authenticated_user", return_value="alice")
    @patch.object(crp, "check_gh_available")
    def test_no_verify_skips_verification(
        self,
        mock_check,
        mock_user,
        mock_id,
        mock_url,
        mock_browser,
        mock_token,
        mock_fork,
        mock_env,
        mock_mise,
        mock_gi,
        mock_remote,
    ):
        with (
            patch.object(crp, "verify_token") as mock_verify,
            patch("sys.argv", ["create-repo-pat.py", "upstream/repo", "-v"]),
        ):
            crp.main()
            mock_verify.assert_not_called()

    @patch.object(crp, "configure_git_remote")
    @patch.object(crp, "ensure_gitignore")
    @patch.object(crp, "ensure_mise_toml")
    @patch.object(crp, "write_dot_env")
    @patch.object(crp, "verify_token")
    @patch.object(crp, "fork_repo")
    @patch.object(crp, "get_token_from_user", return_value="tok")
    @patch.object(crp, "open_in_browser")
    @patch.object(crp, "build_pat_url", return_value="url")
    @patch.object(crp, "get_repo_id", return_value=1)
    @patch.object(crp, "get_authenticated_user", return_value="alice")
    @patch.object(crp, "check_gh_available")
    def test_no_remote_skips_remote_config(
        self,
        mock_check,
        mock_user,
        mock_id,
        mock_url,
        mock_browser,
        mock_token,
        mock_fork,
        mock_verify,
        mock_env,
        mock_mise,
        mock_gi,
        mock_remote,
    ):
        with patch("sys.argv", ["create-repo-pat.py", "upstream/repo", "-r"]):
            crp.main()
            mock_remote.assert_not_called()

    @patch.object(crp, "get_repo_id", return_value=1)
    @patch.object(crp, "get_authenticated_user", return_value="alice")
    @patch.object(crp, "check_gh_available")
    def test_no_fork_skips_fork(self, mock_check, mock_user, mock_id):
        with (
            patch.object(crp, "fork_repo") as mock_fork,
            patch("sys.argv", ["create-repo-pat.py", "upstream/repo", "-f", "-n"]),
            self.assertRaises(SystemExit),
        ):
            crp.main()
            mock_fork.assert_not_called()


# ─── check-pat-expiry.py tests ───


class TestReadExpiresFromEnvFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.orig_cwd = os.getcwd()
        os.chdir(self.tmpdir)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reads_from_env_file(self):
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write("GH_TOKEN=abc\nGH_TOKEN_EXPIRES=2027-01-15\n")
        result = cpe.read_expires_from_env_file()
        self.assertEqual(result, "2027-01-15")

    def test_no_env_file(self):
        result = cpe.read_expires_from_env_file()
        self.assertIsNone(result)

    def test_env_file_without_expires(self):
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write("GH_TOKEN=abc\n")
        result = cpe.read_expires_from_env_file()
        self.assertIsNone(result)

    def test_commented_line_ignored(self):
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write("# GH_TOKEN_EXPIRES=2027-01-15\n")
        result = cpe.read_expires_from_env_file()
        self.assertIsNone(result)

    def test_empty_value_returns_none(self):
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write("GH_TOKEN_EXPIRES=\n")
        result = cpe.read_expires_from_env_file()
        self.assertIsNone(result)


class TestGuardPathForProject(unittest.TestCase):
    def test_includes_project_name(self):
        with patch("os.getcwd", return_value="/home/user/myproject"):
            path = cpe.guard_path_for_project()
            self.assertIn("myproject-", path)

    def test_includes_today_date(self):
        today = datetime.date.today().isoformat()
        with patch("os.getcwd", return_value="/home/user/myproject"):
            path = cpe.guard_path_for_project()
            self.assertIn(today, path)

    def test_custom_guard_dir(self):
        with patch("os.getcwd", return_value="/home/user/myproject"):
            path = cpe.guard_path_for_project(guard_dir="/custom/cache")
            self.assertTrue(path.startswith("/custom/cache/"))

    def test_xdg_cache_home_override(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": "/xdg/cache"}):
            expected = os.path.join("/xdg/cache", "pat-expiry-warned")
            self.assertEqual(cpe._guard_dir(), expected)


class TestAlreadyWarnedToday(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_guard_file(self):
        with patch.object(
            cpe,
            "guard_path_for_project",
            return_value=os.path.join(self.tmpdir, "guard"),
        ):
            self.assertFalse(cpe.already_warned_today())

    def test_guard_file_exists(self):
        guard = os.path.join(self.tmpdir, "guard")
        with open(guard, "w") as f:
            f.write("")
        with patch.object(cpe, "guard_path_for_project", return_value=guard):
            self.assertTrue(cpe.already_warned_today())


class TestMarkWarnedToday(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.guard = os.path.join(self.tmpdir, "guard")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_creates_guard_file(self):
        with patch.object(cpe, "guard_path_for_project", return_value=self.guard):
            cpe.mark_warned_today()
        self.assertTrue(os.path.isfile(self.guard))

    def test_creates_parent_dirs(self):
        nested = os.path.join(self.tmpdir, "a", "b", "guard")
        with patch.object(cpe, "guard_path_for_project", return_value=nested):
            cpe.mark_warned_today()
        self.assertTrue(os.path.isfile(nested))


def _run_cpe_main_with_env(env_dict):
    with patch.dict(os.environ, env_dict, clear=False):
        return cpe.main()


class TestCheckPatExpiryMain(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.orig_cwd = os.getcwd()
        self._guard_dir_patch = patch.object(
            cpe, "_guard_dir", return_value=os.path.join(self.tmpdir, "guard")
        )
        self._guard_dir_patch.start()
        os.chdir(self.tmpdir)

    def tearDown(self):
        self._guard_dir_patch.stop()
        os.chdir(self.orig_cwd)
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_expires_env_returns_0(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cpe.main(), 0)

    def test_expires_far_away_returns_0(self):
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": "2099-12-31"}):
            self.assertEqual(cpe.main(), 0)

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_expires_soon_warns_returns_0(self, mock_err):
        soon = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}):
            result = cpe.main()
        self.assertEqual(result, 0)
        self.assertIn("expires on", mock_err.getvalue())
        self.assertIn("5 day", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_expires_today_warns_returns_1(self, mock_err):
        today = datetime.date.today().isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": today}):
            result = cpe.main()
        self.assertEqual(result, 1)
        self.assertIn("EXPIRED", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_already_expired_warns_returns_1(self, mock_err):
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": "2020-01-01"}):
            result = cpe.main()
        self.assertEqual(result, 1)
        self.assertIn("EXPIRED", mock_err.getvalue())

    def test_once_per_day_guard_returns_0(self):
        soon = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}):
            first = cpe.main()
            self.assertEqual(first, 0)
        with (
            patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}),
            patch("sys.stderr", new_callable=io.StringIO) as mock_err,
        ):
            second = cpe.main()
        self.assertEqual(second, 0)
        self.assertEqual(mock_err.getvalue(), "")

    def test_invalid_date_returns_2(self):
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": "not-a-date"}):
            self.assertEqual(cpe.main(), 2)

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_exactly_14_days_warns_returns_0(self, mock_err):
        boundary = (datetime.date.today() + datetime.timedelta(days=14)).isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": boundary}):
            result = cpe.main()
        self.assertEqual(result, 0)
        self.assertIn("14 day", mock_err.getvalue())

    def test_exactly_15_days_returns_0(self):
        safe = (datetime.date.today() + datetime.timedelta(days=15)).isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": safe}):
            self.assertEqual(cpe.main(), 0)

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_singular_day_wording_returns_0(self, mock_err):
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": tomorrow}):
            result = cpe.main()
        self.assertEqual(result, 0)
        self.assertIn("1 day remaining", mock_err.getvalue())
        self.assertNotIn("1 days", mock_err.getvalue())

    def test_per_project_isolation_returns_0(self):
        soon = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()

        dir_a = os.path.join(self.tmpdir, "project_a")
        dir_b = os.path.join(self.tmpdir, "project_b")
        os.makedirs(dir_a)
        os.makedirs(dir_b)

        os.chdir(dir_a)
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}):
            self.assertEqual(cpe.main(), 0)

        os.chdir(dir_b)
        with (
            patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}),
            patch("sys.stderr", new_callable=io.StringIO) as mock_err,
        ):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_reads_from_env_file_fallback_returns_0(self, mock_err):
        soon = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write(f"GH_TOKEN_EXPIRES={soon}\n")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_env_var_takes_precedence_over_file_returns_0(self, mock_err):
        soon = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
        far = "2099-12-31"
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write(f"GH_TOKEN_EXPIRES={far}\n")
        with patch.dict(os.environ, {"GH_TOKEN_EXPIRES": soon}):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_whitespace_in_env_value_returns_0(self, mock_err):
        soon = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write(f"GH_TOKEN_EXPIRES=  {soon}  \n")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())

    @patch("sys.stderr", new_callable=io.StringIO)
    def test_multiple_values_in_env_file_returns_0(self, mock_err):
        soon = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write(f"GH_TOKEN=tok123\nGH_TOKEN_EXPIRES={soon}\nGITHUB_TOKEN=tok123\n")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())

    def test_empty_string_env_var_falls_back_to_file_returns_0(self):
        soon = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        with open(os.path.join(self.tmpdir, ".env"), "w") as f:
            f.write(f"GH_TOKEN_EXPIRES={soon}\n")
        with (
            patch.dict(os.environ, {"GH_TOKEN_EXPIRES": ""}, clear=False),
            patch("sys.stderr", new_callable=io.StringIO) as mock_err,
        ):
            self.assertEqual(cpe.main(), 0)
        self.assertIn("expires on", mock_err.getvalue())


if __name__ == "__main__":
    unittest.main()
