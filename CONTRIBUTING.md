# Contributing to Aegis

## The push rule

**Only a human pushes to this repository, from the machine that holds the
authoritative working copy.**

No automated agent, assistant, or sandboxed session runs `git push` on this
repo — not for a one-line fix, not for a "verified" change. Agents end their
work by handing over a commit and a diff; a human reviews it and pushes.

This is not ceremony. During early development this repo was written to from
three independent surfaces — a local machine, two separate agent sandboxes,
and the github.com web editor — and `main` diverged: commits that had been
made and reported as done were sitting unpushed in a sandbox while a different
commit landed on `main` from the web UI. Nobody noticed until someone read the
live repo instead of a local `origin/main` cache.

Two habits prevent the whole class of problem:

1. One authoritative working copy. Everything else proposes; it does not write.
2. `git ls-remote origin` (or just open the repo in a browser) before believing
   any claim about what is on `main`. "Committed" and "pushed" are different
   claims, and only the second one is visible to anyone else.

## Before you push

```bash
cd backend && pytest          # expect: 84 passed, ~11s
cd ../frontend && npm run build
```

Both run in CI on every push and pull request (`.github/workflows/ci.yml`).

## Security-relevant configuration

`backend/app/core/config.py` contains a `_fail_closed` validator that refuses
to boot when `ENV=production` and any of the following is true:

- `SECRET_KEY` is a placeholder or shorter than 32 characters
- `QDRANT_API_KEY` is empty
- `BCRYPT_ROUNDS` is below 12
- `COOKIE_SECURE` is false

Each of these has a test in `backend/tests/test_config.py`. If you add a
production-critical setting, add it to the validator **and** to those tests —
a fail-closed check with no test is a check that will quietly stop working.

The test suite deliberately runs bcrypt at cost 4 (set in
`backend/tests/conftest.py`) so ~170 hashes don't dominate the run. The
production floor of 12 is enforced by the validator above; the low test cost
cannot leak into a deployment.
