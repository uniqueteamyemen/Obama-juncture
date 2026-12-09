# Repository Engineering Invariants & Forbidden Regressions (`Obama-juncture`)

Every contributor and automated coding agent MUST read and obey these invariants before modifying any file.

## 1. CI Checkout & Branch Persistence (`7a03ded` Invariant)
- **Rule:** In `.github/workflows/gate-check.yml`, the checkout step MUST stay:
  `ref: ${{ github.event.pull_request.head.sha || github.ref }}`
  (with `fetch-depth: 0` so `--changed-from` can resolve base/before SHAs).
- **Forbidden:** Never replace `github.ref` with `github.sha`.
- **Why:** `github.sha` checks out `main` in `detached HEAD` state on `push` events, causing `Persist status fields on main only` (`git commit && git push`) to fail with exit code 128 while PR runs hide the bug. This exact regression had to be fixed in commit `7a03ded`.

## 2. PR Isolated `--write` & `GATE_MODE` Contract (`118e32a` Invariant)
- **Rule:** `pull_request` and `push` runs execute `python scripts/run_gate.py --write` (guarded on PRs by `Rehearse isolated write path on PR`), while `GATE_MODE` and `GATE_OFFLINE` are strictly `workflow_dispatch` controls.
- **Forbidden:** Never switch PR runs away from `--write` to `--dry-run`, never alter `GATE_MODE` / `GATE_OFFLINE` contract keys, and never commit or push gate working-tree changes from a `pull_request` run.
- **Why:** `Rehearse isolated write path on PR` and `tests/test_gate.py` enforce this split; prior attempts to alter `--write` / `GATE_MODE` broke workflow stability.

## 3. Evidence Gate Integrity & Host-Safe Concurrency
- **Rule:** Preserve live + Wayback dual screening, `0.65` overlap threshold, `fetch_source.cache_clear()`, and deterministic output schemas (`outputs/gate_summary.md`, `outputs/gate_report.md`, `outputs/gate_results.csv`, `outputs/labels.json`, `outputs/artifact_manifest.json`).
- **Concurrency & Retries:** Always serialize requests per hostname (`_host_lock`) within each runner/process, especially `web.archive.org`; independent matrix shards may run in parallel provided each shard enforces `_host_lock` locally. Each shard VM/IP is limited to one concurrent request per hostname from that runner, while separate shard VMs/IPs may concurrently access the same hostname. Keep HTTP `403` and `404` terminal (`unavailable` on first response) and retry only transient network errors and retryable HTTP statuses `{408, 425, 429, 500, 502, 503, 504}`.
- **Incremental Mode:** Never reuse `--changed-from` baselines when `offline=True`, when `GATE_CORE_FILES` changed, on `workflow_dispatch` or `schedule`, or when a row is modified, unpassed, or lacks a valid matching archive URL.

## 4. Frozen `v2` Isolation & Historical Description Integrity
- **Forbidden:** Never modify `scripts/detect_juncture.py`, `data/timeline.csv`, `data/anchors.csv`, or `data/divergence_pairs.csv` during `v3` work.
- **Descriptions:** Never delete or alter verified historical details in `event_description` merely to inflate token overlap against an incomplete source. Improve the primary source in a dedicated `v2` PR if ever warranted.

## 5. Scientific Discipline & Verification
- **Strict Causality (`No-Lookahead`):** Predictions/classifications at quarter `t` may depend ONLY on `[t_0 .. t]`.
- **No Motive Inference:** Record observable attention and institutional status only; never infer intent or bad faith.
- **Zero Fabrication:** Never invent URLs, Wayback timestamps, or test results. Always run `RUN_V2_IMPLEMENTATION_TESTS=1 python3 -m unittest discover -s tests -v` before pushing when a local copy is available.
