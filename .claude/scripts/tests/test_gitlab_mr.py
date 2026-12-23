import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gitlab_mr  # noqa: E402

ENC_PROJECT = "s16%2Fb05%2Fpjt%2F999_final%2Ffinal_kangjihwan_leejeonghun"


class FakeResp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self._data = data
        self.headers = headers or {}
        self.text = str(data)

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, *responses):
        self.queue = list(responses)
        self.calls = []

    def request(self, method, url, headers=None, params=None, json=None, timeout=None):
        self.calls.append({"method": method, "url": url, "params": params, "json": json})
        return self.queue.pop(0)


def cfg(token="t"):
    return gitlab_mr.Config("https://lab.ssafy.com", gitlab_mr.DEFAULT_PROJECT, token)


def env_root(text):
    d = Path(tempfile.mkdtemp())
    (d / ".env").write_text(text, encoding="utf-8")
    return d


class TestConfig(unittest.TestCase):
    def test_load_config_env_file_and_override(self):
        root = env_root("# c\nGITLAB_TOKEN=a\n")
        c = gitlab_mr.load_config(root, {"GITLAB_TOKEN": "b"})
        self.assertEqual(c.token, "b")
        self.assertEqual(c.url, "https://lab.ssafy.com")
        self.assertEqual(c.project, gitlab_mr.DEFAULT_PROJECT)

    def test_missing_token(self):
        root = env_root("GITLAB_TOKEN=\n")
        with self.assertRaises(gitlab_mr.ConfigError):
            gitlab_mr.load_config(root, {})
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            code = gitlab_mr.main(["find", "x"], environ={}, root=root)
        self.assertEqual(code, 2)
        self.assertIn("GITLAB_TOKEN", err.getvalue())


class TestApi(unittest.TestCase):
    def test_project_path_encoded(self):
        s = FakeSession(FakeResp(data=[{"iid": 1, "state": "opened", "created_at": "1"}]))
        gitlab_mr.GitLab(cfg(), s).find_mr("feature/x")
        call = s.calls[0]
        self.assertTrue(call["url"].startswith(
            f"https://lab.ssafy.com/api/v4/projects/{ENC_PROJECT}/merge_requests"))
        self.assertEqual(call["params"]["source_branch"], "feature/x")

    def test_find_mr_none(self):
        s = FakeSession(FakeResp(data=[]))
        self.assertIsNone(gitlab_mr.GitLab(cfg(), s).find_mr("x"))
        out = io.StringIO()
        with redirect_stdout(out):
            code = gitlab_mr.main(["find", "x"], session=FakeSession(FakeResp(data=[])),
                                  environ={"GITLAB_TOKEN": "t"}, root=env_root(""))
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue().strip(), "null")

    def test_threads_pagination(self):
        note = lambda i: {"id": i, "body": "b", "author": {"username": "u"}}  # noqa: E731
        s = FakeSession(
            FakeResp(data=[{"id": "d1", "notes": [note(1)]}], headers={"X-Next-Page": "2"}),
            FakeResp(data=[{"id": "d2", "notes": [note(2)]}], headers={"X-Next-Page": ""}),
        )
        ts = gitlab_mr.GitLab(cfg(), s).threads(26)
        self.assertEqual([t["id"] for t in ts], ["d1", "d2"])
        self.assertEqual(len(s.calls), 2)
        self.assertEqual(s.calls[1]["params"]["page"], "2")

    def test_threads_drop_system_and_open_filter(self):
        data = [
            {"id": "sys", "notes": [{"id": 1, "system": True}]},
            {"id": "done", "notes": [{"id": 2, "resolvable": True, "resolved": True}]},
            {"id": "open", "notes": [{"id": 3, "resolvable": True, "resolved": False}]},
        ]
        ts = gitlab_mr.GitLab(cfg(), FakeSession(FakeResp(data=data))).threads(26)
        self.assertEqual([t["id"] for t in ts], ["done", "open"])
        ts = gitlab_mr.GitLab(cfg(), FakeSession(FakeResp(data=data))).threads(26, only_open=True)
        self.assertEqual([t["id"] for t in ts], ["open"])

    def test_comment_line_position(self):
        s = FakeSession(
            FakeResp(data={"diff_refs": {"base_sha": "b", "start_sha": "s", "head_sha": "h"}}),
            FakeResp(data={"id": "d", "notes": [{"id": 9}]}),
        )
        r = gitlab_mr.GitLab(cfg(), s).comment(26, "본문", "a.py", 3)
        self.assertEqual(r, {"discussion_id": "d", "note_id": 9})
        self.assertEqual(s.calls[1]["json"]["position"], {
            "position_type": "text", "base_sha": "b", "start_sha": "s", "head_sha": "h",
            "new_path": "a.py", "old_path": "a.py", "new_line": 3})
        self.assertTrue(s.calls[1]["url"].endswith("/merge_requests/26/discussions"))

    def test_http_error_hides_token(self):
        s = FakeSession(FakeResp(status=400, data={"message": "line_code invalid"}))
        with self.assertRaises(gitlab_mr.GitLabError) as cm:
            gitlab_mr.GitLab(cfg("secret-xyz"), s).comment(26, "x")
        msg = str(cm.exception)
        self.assertIn("400", msg)
        self.assertIn("line_code invalid", msg)
        self.assertNotIn("secret-xyz", msg)

    def test_cli_body_file_utf8(self):
        f = Path(tempfile.mkdtemp()) / "body.md"
        f.write_text("필수: 첫 줄\n둘째 줄", encoding="utf-8")
        s = FakeSession(FakeResp(data={"id": "d", "notes": [{"id": 1}]}))
        with redirect_stdout(io.StringIO()):
            code = gitlab_mr.main(["comment", "26", "--body-file", str(f)], session=s,
                                  environ={"GITLAB_TOKEN": "t"}, root=env_root(""))
        self.assertEqual(code, 0)
        self.assertEqual(s.calls[0]["json"]["body"], "필수: 첫 줄\n둘째 줄")


class TestFixes(unittest.TestCase):
    def run_cli(self, argv, session):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gitlab_mr.main(argv, session=session, environ={"GITLAB_TOKEN": "t"}, root=env_root(""))
        return code, out.getvalue(), err.getvalue()

    def test_describe_puts_description(self):
        f = Path(tempfile.mkdtemp()) / "d.md"
        f.write_text("**작성자 요약**\n1. 가", encoding="utf-8")
        s = FakeSession(FakeResp(data={"iid": 26, "web_url": "u"}))
        code, out, _ = self.run_cli(["describe", "26", "--body-file", str(f)], s)
        self.assertEqual(code, 0)
        self.assertEqual(s.calls[0]["method"], "PUT")
        self.assertTrue(s.calls[0]["url"].endswith("/merge_requests/26"))
        self.assertEqual(s.calls[0]["json"], {"description": "**작성자 요약**\n1. 가"})

    def test_whoami_and_find_author(self):
        s = FakeSession(FakeResp(data={"id": 1, "username": "jh", "name": "정훈"}))
        code, out, _ = self.run_cli(["whoami"], s)
        self.assertEqual(code, 0)
        self.assertEqual(s.calls[0]["url"], "https://lab.ssafy.com/api/v4/user")
        self.assertIn('"username": "jh"', out)
        s = FakeSession(FakeResp(data=[{"iid": 1, "state": "opened", "created_at": "1",
                                        "author": {"username": "kh"}}]))
        self.assertEqual(gitlab_mr.GitLab(cfg(), s).find_mr("b")["author"], "kh")

    def test_401_hint(self):
        s = FakeSession(FakeResp(status=401, data={"message": "401 Unauthorized"}))
        code, out, err = self.run_cli(["find", "b"], s)
        self.assertEqual(code, 1)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("api", err)
        self.assertIn("만료", err)

    def test_error_body_not_dict(self):
        s = FakeSession(FakeResp(status=500, data=["x"]))
        code, _, err = self.run_cli(["find", "b"], s)
        self.assertEqual(code, 1)
        self.assertIn("500", err)

    def test_diff_refs_missing(self):
        f = Path(tempfile.mkdtemp()) / "b.md"
        f.write_text("x", encoding="utf-8")
        s = FakeSession(FakeResp(data={"diff_refs": None}))
        code, _, err = self.run_cli(["comment", "26", "--body-file", str(f), "--path", "a.py", "--line", "1"], s)
        self.assertEqual(code, 1)
        self.assertIn("diff", err)

    def test_ok_response_not_json(self):
        class Bad(FakeResp):
            def json(self):
                raise ValueError("no json")
        code, _, err = self.run_cli(["find", "b"], FakeSession(Bad(data="<html>")))
        self.assertEqual(code, 1)
        self.assertIn("JSON", err)


if __name__ == "__main__":
    unittest.main()
