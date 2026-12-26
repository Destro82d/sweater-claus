# 🎄 Sweater Claus — Fly.io Hack-mas entry

The agent in the ugliest sweater on the internet. It **acts**: point it at a
labelled bug issue and it reproduces the bug, fixes it, proves the fix with
tests, and opens the PR with a proof comment — through the Sprites **GitHub
connector**, so your GitHub token never sits on the Sprite.

Built Dec 26, 2026 during Hack-mas (Dec 26–Jan 1). Deterministic, stdlib-only
Python. No paid model API, no dependencies.

**Live demo:** https://sweater-claus-caltr.sprites.app (public Sprite URL,
`http` service on port 8080; sprite sleeps when idle and wakes on visit).
Verified Dec 26 LIVE: `/health` mode `live-connector`; one click read labelled
[issue #1](https://github.com/Destro82d/sweater-claus-demo-shop/issues/1) in the
seeded [demo shop](https://github.com/Destro82d/sweater-claus-demo-shop),
reproduced failing tests, fixed, proved green, and opened real
[PR #2](https://github.com/Destro82d/sweater-claus-demo-shop/pull/2) +
proof comment — all through the GitHub connector gateway
(`http://sprite.internal/v1/gateway/github/<connection-id>` + normal GitHub
REST path, no Authorization header; gateway attaches the credential).
Code: https://github.com/Destro82d/sweater-claus

## Run locally ($0)

```bash
cd hackmas
python3 server.py            # http://localhost:8080
python3 -m unittest discover -s tests -v
python3 -m sweater_claus.engine   # CLI run, prints JSON report
```

Click **🧶 FIX IT, CLAUS!** — one click runs the whole loop on the seeded
failing-test repo (`seeded_repo/`, issue #42: `apply_discount(100, 10)`
returns -900) and shows every step plus the diff.

## Demo mode vs live mode (honesty)

- **Demo mode (default, no env):** operates on the seeded local repo copy and
  generates a PR *packet* (`out/pr_packet.json`, `out/fix.diff`): branch name,
  PR title/body, proof comment, diff. The UI says plainly: **no real GitHub
  PR is created or claimed.**
- **Live mode (Sprite service env `SWEATER_LIVE=1`, `SWEATER_REPO`,
  `SWEATER_ISSUE_NUMBER`):** gateway base is discovered from
  `http://sprite.internal/v1/gateway/list?provider=github`
  (`connections[].gateway_base_url`), then plain GitHub REST paths are called
  on it with **no Authorization header**. Flow: read labelled issue + files →
  reproduce/prove locally → create branch → commit fix → open PR → proof
  comment. If any call fails, the run reports FAILED; it never fakes success
  (mock-gateway + failure tests cover both).

The fix engine is deliberately deterministic: it only applies auditable fix
recipes it can prove by rerunning the test suite (fail → fix → green), and
escalates to a human when no recipe matches instead of guessing.

## Sprite deploy (Hack-mas, $1-credit burst discipline)

No card. No-card Fly = $1 welcome credit (7 days); a heavy Sprite burns
~$0.16/hr, so ~6 heavy hours total. Rules we follow:

1. Build/test **off-Sprite** (here, $0). The Sprite only runs the demo.
2. Create Fly account + Sprite, connect the **GitHub connector** (OAuth in
   Fly's UI; token stays with the connector).
3. Copy this folder onto the Sprite, run `PORT=8080 python3 server.py`
   (stdlib only — nothing to install, boots in seconds).
4. Register the `http` service with `SWEATER_LIVE=1 SWEATER_REPO=... 
   SWEATER_ISSUE_NUMBER=...` for the live PR beat; leave unset for demo mode.
5. Demo in short bursts, let the Sprite sleep between (asleep ≈ cold storage
   only). Submit Dec 28 evening, well before the Jan 1 midnight PST close.

## Layout

- `server.py` — ugly-sweater dashboard (the Ugliest Sweater shot)
- `sweater_claus/engine.py` — reproduce → diagnose → fix → prove → PR packet
- `seeded_repo/` — failing-test fixture (issue #42)
- `tests/` — engine honesty + fix tests
- `SUBMISSION.md` — paste-ready submission draft
