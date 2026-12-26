"""Deterministic fix engine. No LLM, no paid API, stdlib only.

Honesty contract:
- DEMO mode (default): seeded local repo, PR *packet* only, never claims
  a real GitHub PR.
- LIVE mode (SWEATER_LIVE=1 or SWEATER_REPO set, on the Sprite): talks to
  the GitHub REST API through the Sprites connector gateway
  (http://sprite.internal/v1/gateway/github/<connection-id> + the normal
  api.github.com path, NO Authorization header — the gateway attaches the
  OAuth credential, so the token never sits on the Sprite). It reads the
  labelled issue and the buggy files from the real repo, reproduces and
  proves the fix locally, then creates a branch, commits the fix, opens a
  PR and comments proof on the issue. Any gateway failure is reported as
  FAILED with no PR claimed.
"""
import base64
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDED = ROOT / "seeded_repo"

ISSUE = {
    "number": 42,
    "title": "apply_discount(100, 10) returns -900 instead of 90",
    "labels": ["bug", "sweater-claus"],
    "body": "10% off 100 should be 90. Getting -900. Percent looks unscaled.",
}
DEFAULT_REPO = "Destro82d/sweater-claus-demo-shop"
TARGET_FILE = "shop.py"
TEST_FILE = "test_shop.py"

RECIPES = [
    (
        "return round(price * (1 - percent), 2)",
        "return round(price * (1 - percent / 100), 2)",
        "percent was used as a fraction (10 = 1000% off); scale by /100",
    ),
]


def run_tests(workdir: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"],
        cwd=workdir, capture_output=True, text=True, timeout=60,
    )
    return {"ok": proc.returncode == 0,
            "output": (proc.stderr or proc.stdout).strip()[-2000:]}


def live_requested() -> bool:
    return bool(os.environ.get("SWEATER_LIVE") or os.environ.get("SWEATER_REPO")
                or os.environ.get("SWEATER_CONNECTOR_URL"))


def mode() -> str:
    return "live-connector" if live_requested() else "demo-local"


def repo_slug() -> str:
    return os.environ.get("SWEATER_REPO", DEFAULT_REPO).strip()


class GatewayError(Exception):
    pass


def _http(method, url, body=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "sweater-claus"},
        method=method,
    )  # deliberately NO Authorization header: gateway attaches credential
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        raise GatewayError(f"{method} {url} -> HTTP {e.code}: {raw[:300]}") from e


def gateway_base() -> str:
    """Explicit env, else discover from the sprite gateway list."""
    url = os.environ.get("SWEATER_CONNECTOR_URL", "").strip()
    if url:
        return url.rstrip("/")
    list_url = os.environ.get(
        "SWEATER_GATEWAY_LIST_URL",
        "http://sprite.internal/v1/gateway/list?provider=github")
    _, data = _http("GET", list_url)
    for c in data.get("connections", []):
        if c.get("provider") == "github" and c.get("gateway_base_url"):
            return c["gateway_base_url"].rstrip("/")
    raise GatewayError("no connected GitHub connector found via gateway list")


class GitHub:
    def __init__(self, base=None):
        self.base = (base or gateway_base()).rstrip("/")

    def call(self, method, path, body=None):
        return _http(method, self.base + path, body)[1]

    def get_file(self, repo, path, ref=None):
        q = f"?ref={ref}" if ref else ""
        data = self.call("GET", f"/repos/{repo}/contents/{path}{q}")
        text = base64.b64decode(data["content"]).decode()
        return text, data["sha"]


def _live_issue(gh, repo):
    num = os.environ.get("SWEATER_ISSUE_NUMBER", "").strip()
    if num:
        issue = gh.call("GET", f"/repos/{repo}/issues/{int(num)}")
    else:
        issues = gh.call("GET", f"/repos/{repo}/issues?state=open&labels=bug&per_page=20")
        labelled = [i for i in issues if "pull_request" not in i]
        if not labelled:
            raise GatewayError(f"no open bug-labelled issue in {repo}")
        issue = labelled[0]
    return {"number": issue["number"], "title": issue["title"],
            "labels": [l["name"] for l in issue.get("labels", [])],
            "body": issue.get("body") or "", "html_url": issue.get("html_url")}


def _act_live(gh, repo, issue, packet, fixed_text, step):
    """Branch -> commit fix -> PR -> proof comment. Returns result dict."""
    meta = gh.call("GET", f"/repos/{repo}")
    base_branch = meta.get("default_branch") or "main"
    ref = gh.call("GET", f"/repos/{repo}/git/ref/heads/{base_branch}")
    base_sha = ref["object"]["sha"]
    branch = packet["branch"]
    try:
        gh.call("POST", f"/repos/{repo}/git/refs",
                {"ref": f"refs/heads/{branch}", "sha": base_sha})
        step("Create branch via connector", f"`{branch}` from {base_branch}@{base_sha[:7]}")
    except GatewayError as e:
        if "422" not in str(e):
            raise
        step("Create branch via connector", f"`{branch}` already exists — reusing it")
    _, file_sha = gh.get_file(repo, TARGET_FILE, ref=branch)
    commit = gh.call("PUT", f"/repos/{repo}/contents/{TARGET_FILE}", {
        "message": f"Fix #{issue['number']}: scale percent in apply_discount\n\n"
                   "Sweater Claus (Hack-mas): reproduced failing tests, "
                   "applied auditable fix, tests green.",
        "content": base64.b64encode(fixed_text.encode()).decode(),
        "sha": file_sha, "branch": branch})
    step("Commit fix via connector",
         f"{TARGET_FILE} committed {(commit.get('commit') or {}).get('sha', '')[:7]}")
    try:
        pr = gh.call("POST", f"/repos/{repo}/pulls", {
            "title": packet["pr_title"], "body": packet["pr_body"],
            "head": branch, "base": base_branch})
    except GatewayError as e:
        if "422" not in str(e):
            raise
        prs = gh.call("GET", f"/repos/{repo}/pulls?state=open&head={repo.split('/')[0]}:{branch}")
        if not prs:
            raise
        pr = prs[0]
        step("Open PR via connector", f"PR already open: {pr['html_url']}")
    else:
        step("Open PR via connector", pr["html_url"])
    comment_body = (f"🎄 Sweater Claus here. Reproduced #{issue['number']} "
                    f"(tests failing), fixed on `{branch}`, tests green. "
                    f"PR: {pr['html_url']}")
    comment = gh.call("POST", f"/repos/{repo}/issues/{issue['number']}/comments",
                      {"body": comment_body})
    step("Proof comment on issue", comment.get("html_url", "posted"))
    packet["proof_comment"] = comment_body
    return {"pr_url": pr["html_url"], "pr_number": pr["number"],
            "branch": branch, "issue_url": issue.get("html_url"),
            "comment_url": comment.get("html_url")}


def run_agent(out_dir: Path | None = None) -> dict:
    steps = []
    def step(name, detail, ok=True):
        steps.append({"name": name, "detail": detail, "ok": ok})

    issue = dict(ISSUE)
    gh = None
    repo = repo_slug()
    sources = None  # (target_text, test_text)
    if live_requested():
        try:
            gh = GitHub()
            issue = _live_issue(gh, repo)
            target_text, _ = gh.get_file(repo, TARGET_FILE)
            test_text, _ = gh.get_file(repo, TEST_FILE)
            sources = (target_text, test_text)
            step("Pick up labelled issue (live via connector)",
                 f"#{issue['number']} {issue['title']} "
                 f"[{', '.join(issue['labels'])}] in {repo}")
        except Exception as e:
            step("Pick up labelled issue (live via connector)",
                 f"connector call FAILED: {e} — no PR claimed", ok=False)
            return {"mode": mode(), "issue": issue, "steps": steps,
                    "fixed": False,
                    "pr_packet": {"branch": f"sweater-claus/fix-issue-{issue['number']}",
                                  "connector_result": None}}
    else:
        step("Pick up labelled issue",
             f"#{issue['number']} {issue['title']} [{', '.join(issue['labels'])}]")

    work = Path(tempfile.mkdtemp(prefix="sweater-claus-"))
    try:
        if sources:
            (work / TARGET_FILE).write_text(sources[0])
            (work / TEST_FILE).write_text(sources[1])
        else:
            for f in SEEDED.iterdir():
                if f.is_file():
                    shutil.copy(f, work / f.name)

        before = run_tests(work)
        step("Reproduce: run tests on seeded repo",
             "FAIL as expected — bug reproduced" if not before["ok"]
             else "tests already pass, nothing to fix", ok=not before["ok"])
        if before["ok"]:
            return {"mode": mode(), "issue": issue, "steps": steps,
                    "fixed": False, "pr_packet": None}

        target = work / TARGET_FILE
        original = target.read_text()
        fixed_text, why = None, None
        for needle, repl, expl in RECIPES:
            if needle in original:
                fixed_text, why = original.replace(needle, repl), expl
                break
        if fixed_text is None:
            step("Diagnose", "no known fix recipe matches — escalating to human, no guess", ok=False)
            return {"mode": mode(), "issue": issue, "steps": steps,
                    "fixed": False, "pr_packet": None}
        step("Diagnose", why)
        target.write_text(fixed_text)

        after = run_tests(work)
        step("Prove: rerun tests after fix",
             "all tests pass" if after["ok"] else "still failing — not shipping", ok=after["ok"])
        if not after["ok"]:
            return {"mode": mode(), "issue": issue, "steps": steps,
                    "fixed": False, "pr_packet": None}

        diff = "".join(difflib.unified_diff(
            original.splitlines(keepends=True),
            fixed_text.splitlines(keepends=True),
            fromfile=f"a/{TARGET_FILE}", tofile=f"b/{TARGET_FILE}"))
        branch = f"sweater-claus/fix-issue-{issue['number']}"
        packet = {
            "branch": branch,
            "pr_title": f"Fix #{issue['number']}: scale percent in apply_discount",
            "pr_body": (f"Fixes #{issue['number']}.\n\n{why}.\n\n"
                        "Tests: failing before, all passing after (unittest). "
                        "Opened by Sweater Claus on a Fly Sprite through the "
                        "GitHub connector — token never on the Sprite."),
            "proof_comment": (f"🎄 Sweater Claus here. Reproduced #{issue['number']}, "
                              f"fixed on `{branch}`, tests green."),
            "diff": diff,
            "tests_before_ok": before["ok"],
            "tests_after_ok": after["ok"],
            "connector_result": None,
        }

        if live_requested():
            try:
                packet["connector_result"] = _act_live(
                    gh, repo, issue, packet, fixed_text, step)
            except Exception as e:  # honest failure, never fake a PR
                step("Act via GitHub connector (token off-Sprite)",
                     f"connector call FAILED: {e} — no PR claimed", ok=False)
                packet["connector_result"] = None
        else:
            step("Act (DEMO mode)",
                 "PR packet generated locally. No real GitHub PR created — "
                 "live mode runs on the Sprite via the GitHub connector.")

        out = out_dir or Path(os.environ.get("SWEATER_OUT_DIR", ROOT / "out"))
        try:
            out.mkdir(parents=True, exist_ok=True)
            (out / "pr_packet.json").write_text(json.dumps(packet, indent=2))
            (out / "fix.diff").write_text(diff)
        except OSError:
            out = Path(tempfile.mkdtemp(prefix="sweater-claus-out-"))
            (out / "pr_packet.json").write_text(json.dumps(packet, indent=2))
            (out / "fix.diff").write_text(diff)
        return {"mode": mode(), "issue": issue, "steps": steps,
                "fixed": True, "pr_packet": packet}
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    print(json.dumps(run_agent(), indent=2))
