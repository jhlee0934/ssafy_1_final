"""GitLab MR 댓글 도우미. peer-review·self-review 스킬이 부른다.

SSAFY GitLab에는 glab이 없고 MR 생성은 push 옵션으로 하므로, 댓글 읽기·쓰기만 REST API로 한다.
승인·병합은 사람이 화면에서 하도록 일부러 넣지 않는다(설계 3절).

    python .claude/scripts/gitlab_mr.py find <branch>
    python .claude/scripts/gitlab_mr.py threads <iid> [--open]
    python .claude/scripts/gitlab_mr.py comment <iid> --body-file F [--path P --line N [--old]]
    python .claude/scripts/gitlab_mr.py reply <iid> <discussion_id> --body-file F
    python .claude/scripts/gitlab_mr.py resolve <iid> <discussion_id>
    python .claude/scripts/gitlab_mr.py describe <iid> --body-file F
    python .claude/scripts/gitlab_mr.py whoami
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
# .env.example에 GitLab 항목이 생기기 전에 받은 .env도 돌도록 주소와 프로젝트는 기본값을 둔다
DEFAULT_URL = "https://lab.ssafy.com"
DEFAULT_PROJECT = "s16/b05/pjt/999_final/final_kangjihwan_leejeonghun"


class ConfigError(Exception):
    pass


class GitLabError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    url: str
    project: str
    token: str


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip("'\"")
    return values


def load_config(root: Path = ROOT, environ: Mapping[str, str] = os.environ) -> Config:
    values = _read_env_file(root / ".env")
    get = lambda key: environ.get(key) or values.get(key) or ""  # noqa: E731
    token = get("GITLAB_TOKEN")
    if not token:
        raise ConfigError(
            "GITLAB_TOKEN이 비어 있다. FOR_HUMAN.md 7절대로 개인 토큰(범위 api)을 만들어 .env에 넣는다"
        )
    return Config(
        url=(get("GITLAB_URL") or DEFAULT_URL).rstrip("/"),
        project=get("GITLAB_PROJECT") or DEFAULT_PROJECT,
        token=token,
    )


@dataclass
class Response:
    status_code: int
    headers: Mapping[str, str]
    text: str

    def json(self):
        return json.loads(self.text) if self.text else None


class UrllibSession:
    """표준 라이브러리만 쓰는 전송 계층. 사람마다 .venv에 깔린 패키지가 달라 requests에 기대지 않는다."""

    def request(self, method, url, headers=None, params=None, json=None, timeout=30) -> Response:
        if params:
            url = f"{url}?{urlencode(params)}"
        data = None
        headers = dict(headers or {})
        if json is not None:
            data = _json_dumps(json).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as resp:
                return Response(resp.status, dict(resp.headers), resp.read().decode("utf-8"))
        except HTTPError as e:
            return Response(e.code, dict(e.headers or {}), e.read().decode("utf-8", "replace"))


def _json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


class GitLab:
    def __init__(self, cfg: Config, session=None):
        self.api = f"{cfg.url}/api/v4"
        self.base = f"{self.api}/projects/{quote(cfg.project, safe='')}"
        self.session = session or UrllibSession()
        self.headers = {"PRIVATE-TOKEN": cfg.token}

    def _request(self, method: str, path: str, *, params=None, json_body=None, project=True):
        url = (self.base if project else self.api) + path
        resp = self.session.request(method, url, headers=self.headers, params=params, json=json_body, timeout=30)
        if resp.status_code >= 400:
            try:
                data = resp.json()
            except ValueError:
                data = None
            detail = (data.get("message") or data.get("error")) if isinstance(data, dict) else None
            detail = detail or data or resp.text[:200]
            # 경로만 남긴다. 헤더(토큰)는 메시지에 절대 넣지 않는다
            msg = f"{method} {path} → {resp.status_code}: {detail}"
            if resp.status_code in (401, 403):
                msg += " (토큰이 틀렸거나 만료됐거나 범위에 api가 없다. FOR_HUMAN.md 7절대로 다시 만든다)"
            raise GitLabError(msg)
        try:
            data = resp.json()
        except ValueError:
            raise GitLabError(f"{method} {path} → {resp.status_code}: 응답이 JSON이 아니다(주소 확인)") from None
        return data, resp.headers

    def _paged(self, path: str, params: dict | None = None) -> list:
        items: list = []
        page = "1"
        while page:
            data, headers = self._request("GET", path, params={**(params or {}), "per_page": 100, "page": page})
            items.extend(data or [])
            page = headers.get("X-Next-Page", "")
        return items

    def whoami(self) -> dict:
        data, _ = self._request("GET", "/user", project=False)
        return {"username": data.get("username"), "name": data.get("name")}

    def describe(self, iid: int, body: str) -> dict:
        # git push 옵션은 줄바꿈을 받지 않아 여러 줄 MR 설명은 MR을 만든 뒤 API로 넣는다
        data, _ = self._request("PUT", f"/merge_requests/{iid}", json_body={"description": body})
        return {"iid": data.get("iid"), "web_url": data.get("web_url")}

    def find_mr(self, branch: str) -> dict | None:
        mrs = self._paged(
            "/merge_requests", {"source_branch": branch, "state": "all", "order_by": "created_at"}
        )
        if not mrs:
            return None
        opened = [m for m in mrs if m.get("state") == "opened"]
        mr = opened[0] if opened else max(mrs, key=lambda m: m.get("created_at", ""))
        keys = ("iid", "title", "state", "web_url", "source_branch", "description", "diff_refs")
        out = {k: mr.get(k) for k in keys}
        out["author"] = (mr.get("author") or {}).get("username")
        return out

    def threads(self, iid: int, only_open: bool = False) -> list[dict]:
        out = []
        for d in self._paged(f"/merge_requests/{iid}/discussions"):
            notes = [n for n in d.get("notes", []) if not n.get("system")]
            if not notes:
                continue
            resolvable = any(n.get("resolvable") for n in notes)
            resolved = all(n.get("resolved") for n in notes if n.get("resolvable")) if resolvable else None
            if only_open and not (resolvable and not resolved):
                continue
            out.append(
                {
                    "id": d["id"],
                    "resolved": resolved,
                    "notes": [
                        {
                            "id": n["id"],
                            "author": (n.get("author") or {}).get("username"),
                            "body": n.get("body"),
                            "created_at": n.get("created_at"),
                            "path": (n.get("position") or {}).get("new_path")
                            or (n.get("position") or {}).get("old_path"),
                            "line": (n.get("position") or {}).get("new_line")
                            or (n.get("position") or {}).get("old_line"),
                        }
                        for n in notes
                    ],
                }
            )
        return out

    def comment(self, iid: int, body: str, path: str | None = None, line: int | None = None,
                old: bool = False) -> dict:
        payload: dict = {"body": body}
        if path:
            # 줄 댓글은 MR의 diff_refs(SHA 세 개)가 있어야 위치가 잡힌다
            mr, _ = self._request("GET", f"/merge_requests/{iid}")
            refs = (mr or {}).get("diff_refs")
            if not refs:
                # MR을 막 만들면 GitLab이 diff를 계산하는 동안 diff_refs가 비어 있다
                raise GitLabError(f"GET /merge_requests/{iid}: diff가 아직 준비되지 않았다. 잠시 뒤 다시 하거나 일반 댓글로 단다")
            payload["position"] = {
                "position_type": "text",
                "base_sha": refs["base_sha"],
                "start_sha": refs["start_sha"],
                "head_sha": refs["head_sha"],
                "new_path": path,
                "old_path": path,
                ("old_line" if old else "new_line"): line,
            }
        # notes가 아니라 discussions로 보내야 resolve할 수 있는 스레드가 된다
        d, _ = self._request("POST", f"/merge_requests/{iid}/discussions", json_body=payload)
        return {"discussion_id": d["id"], "note_id": d["notes"][0]["id"]}

    def reply(self, iid: int, discussion_id: str, body: str) -> dict:
        n, _ = self._request(
            "POST", f"/merge_requests/{iid}/discussions/{discussion_id}/notes", json_body={"body": body}
        )
        return {"note_id": n["id"]}

    def resolve(self, iid: int, discussion_id: str) -> dict:
        self._request("PUT", f"/merge_requests/{iid}/discussions/{discussion_id}", params={"resolved": "true"})
        return {"id": discussion_id, "resolved": True}


def _body(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def main(argv: list[str] | None = None, session=None,
         environ: Mapping[str, str] = os.environ, root: Path = ROOT) -> int:
    # Windows 콘솔 기본 인코딩(cp949)이면 한글 본문·오류가 깨진다
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="gitlab_mr")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find"); s.add_argument("branch")
    s = sub.add_parser("threads"); s.add_argument("iid", type=int); s.add_argument("--open", action="store_true")
    s = sub.add_parser("comment"); s.add_argument("iid", type=int); s.add_argument("--body-file", required=True)
    s.add_argument("--path"); s.add_argument("--line", type=int); s.add_argument("--old", action="store_true")
    s = sub.add_parser("reply"); s.add_argument("iid", type=int); s.add_argument("discussion_id")
    s.add_argument("--body-file", required=True)
    s = sub.add_parser("resolve"); s.add_argument("iid", type=int); s.add_argument("discussion_id")
    s = sub.add_parser("describe"); s.add_argument("iid", type=int); s.add_argument("--body-file", required=True)
    sub.add_parser("whoami")
    args = p.parse_args(argv)

    try:
        gl = GitLab(load_config(root, environ), session)
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    try:
        if args.cmd == "find":
            result = gl.find_mr(args.branch)
        elif args.cmd == "threads":
            result = gl.threads(args.iid, args.open)
        elif args.cmd == "comment":
            if args.path and args.line is None:
                p.error("--path에는 --line이 필요하다")
            result = gl.comment(args.iid, _body(args.body_file), args.path, args.line, args.old)
        elif args.cmd == "reply":
            result = gl.reply(args.iid, args.discussion_id, _body(args.body_file))
        elif args.cmd == "describe":
            result = gl.describe(args.iid, _body(args.body_file))
        elif args.cmd == "whoami":
            result = gl.whoami()
        else:
            result = gl.resolve(args.iid, args.discussion_id)
    except (GitLabError, URLError, OSError) as e:
        print(e if isinstance(e, GitLabError) else f"GitLab 연결 실패: {type(e).__name__}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result is None else 0


if __name__ == "__main__":
    sys.exit(main())
