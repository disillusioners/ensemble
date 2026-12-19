# Browser harness — interactive live-view (Q&A) write path

A real-browser harness for the interactive Q&A page's write path, plus a
fixture server that publishes ONE such page through the REAL daemon
routers and REAL services.

The harness drives headless Chromium over the DevTools protocol: it
passes the passcode interstitial, waits for the question page, clicks a
required answer, runs six controls, writes a PNG screenshot, prints ONE
JSON summary, and exits `0` iff the observed shape matches `QA_EXPECT`.

| file | what it is |
| --- | --- |
| `qa_write_path_harness.mjs` | the harness (Node ≥ 22, ZERO npm dependencies) |
| `serve_qa_fixture.py` | the fixture server (real routers + real services) |
| `README.md` | this file |

## Runtime

* **Node ≥ 22** — the CDP client uses the global `WebSocket` and
  `fetch`; there is no `package.json` and no dependency to install.
  Tested with `/home/nea/.nvm/versions/node/v24.23.0/bin/node`
  (v24.23.0). The harness refuses to run on older Node (no global
  `WebSocket`).
* **Chromium** — the Playwright build already vendored on this host:
  `~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome`
  (override with `CHROME_BIN`). **Fallback**: if that binary is
  absent, the harness falls back to the vendored headless shell at
  `~/.cache/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-linux64/chrome-headless-shell`.
  There is no other fallback — if neither exists, the harness exits 2
  with the tried paths. Both use the same launch flags
  (`--headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage`).
* **Python** — the WORKTREE's own venv interpreter, used ONLY for the
  fixture server: `$WT/.venv/bin/python` with `PYTHONPATH=$WT` (the
  repo's venv carries an EDITABLE install pointing at some OTHER
  worktree — the fixture asserts the resolved module paths and refuses
  to serve code from another tree).

No other configuration is required: the URL and the passcode are
arguments, never hardcoded.

## ENV / ARGV table (nothing hardcoded)

### Harness (`qa_write_path_harness.mjs`)

| variable | meaning | default |
| --- | --- | --- |
| `QA_URL` | the page URL to drive (**required**). The split lane points this at its own port. | — |
| `QA_PASSCODE` | typed into the interstitial's `#code` field | `""` |
| `QA_EXPECT` | `pass` \| `fail` \| `csp-block` — the shape a zero exit demands | `pass` |
| `QA_OUT_DIR` | screenshot directory | `/tmp` |
| `QA_CDP_PORT` | DevTools port | `9333` |
| `QA_TIMEOUT_MS` | per-step timeout | `30000` |
| `QA_CONTROL` | `no-token` (default, arms the browser-level write-token control) \| `off` (disarms) | `no-token` |
| `CHROME_BIN` | browser binary override | the Playwright chromium-1223 build (then the headless shell) |

### Fixture (`serve_qa_fixture.py`)

| argument / env | meaning | default |
| --- | --- | --- |
| `--host` | bind host | `127.0.0.1` |
| `--port` | bind port | `9899` |
| `--workdir` | directory for the temp reports root + SQLite file | a fresh temp dir (removed on exit) |
| `--keep-workdir` | keep the workdir (debugging) | off |
| `--omit-connect-self` / `QA_OMIT_CONNECT_SELF=1` | serve the page with `connect-src 'none'` instead of `'self'` (the CSP negative control) | off |
| `--cors-allow-origin` (repeatable) | override the CORS allow-list (diagnostic only) | `https://www.ensem.dev` |

## Daemon config the harness expects of the running service

The harness assumes the running daemon exposes the **public lane** with
the default `ENSEMBLE_LIVE_VIEWS_*` configuration and NO auth on the
public lane:

* The page is reachable at `/views/public/reports/<rel>` (the reports
  root, daemon-injected, `allowed_extensions=["html"]`).
* The interactive endpoints are under
  `/views/public/interactive/<view_id>/{state,answer,commit,notify}`.
* A passcode row is minted for `(reports, <rel>)` so the interstitial
  is satisfiable.
* No auth on the public lane (the `/views/public/**` prefix is the
  anonymous surface; `resolve_views_session` returns `None`).

**If the split's standalone process differs**: the harness takes
`QA_URL` (never constructs a host:port) and drives whatever URL it is
given, so a standalone listener on `192.168.1.151:9850` with the same
`/views/public` prefix works unchanged — just point `QA_URL` at it.
Two caveats the split lane must honour:

1. **The interstitial requires a loopback or HTTPS origin.** The
   daemon's passcode verify refuses a plain-HTTP non-loopback request
   (the `Secure`-cookie hazard gate: `_is_loopback_https_exempt`). On a
   non-loopback plain-HTTP host (e.g. `192.168.1.151:9850`) the verify
   POST returns the "Secure connection required" page and the
   interstitial can never be satisfied. The split lane MUST serve the
   public surface over HTTPS (or bind a loopback address) for the
   harness to drive it.
2. **The page's fetch targets are RELATIVE** (`const BASE =
   "/views/public/interactive/" + VIEW_ID`), so they resolve against
   the page's own origin. The harness never constructs a host:port.

## Commands

### (i) Fixture-served PASS run

```sh
WT=/home/nea/ensemble-src-wt-sidecar-notify-fix
cd "$WT" && env -u OPENAI_API_KEY -u SYSTEM_ENCRYPTION_KEY -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DATA_DIR ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_SELF_ENV=dev DAEMON_LOG_DIR=/tmp/iqa-logs PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$WT" "$WT/.venv/bin/python" tests/browser/serve_qa_fixture.py --port 9899 --workdir "$(mktemp -d)"
```

The fixture prints `QA_URL=...`, `QA_PASSCODE=...`, `db_backend=sqlite` and
`QA_FIXTURE_SCRUBBED_ENV_VARS=...` to its log. Then:

```sh
QA_URL="http://127.0.0.1:9899/views/public/reports/qa-fixture.html" QA_PASSCODE="<from above>" QA_EXPECT=pass QA_OUT_DIR=/tmp/iqa-shots node tests/browser/qa_write_path_harness.mjs
```

### (ii) `csp-block` run

```sh
WT=/home/nea/ensemble-src-wt-sidecar-notify-fix
cd "$WT" && env -u OPENAI_API_KEY -u SYSTEM_ENCRYPTION_KEY -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DATA_DIR ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_SELF_ENV=dev DAEMON_LOG_DIR=/tmp/iqa-logs PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$WT" "$WT/.venv/bin/python" tests/browser/serve_qa_fixture.py --port 9899 --workdir "$(mktemp -d)" --omit-connect-self
QA_URL="http://127.0.0.1:9899/views/public/reports/qa-fixture.html" QA_PASSCODE="<from above>" QA_EXPECT=csp-block QA_OUT_DIR=/tmp/iqa-shots node tests/browser/qa_write_path_harness.mjs
```

### (iii) `no-token` control (armed by default)

```sh
QA_URL="http://127.0.0.1:9899/views/public/reports/qa-fixture.html" QA_PASSCODE="<from above>" QA_EXPECT=pass QA_CONTROL=no-token QA_OUT_DIR=/tmp/iqa-shots node tests/browser/qa_write_path_harness.mjs
```

(`QA_CONTROL=off` disarms the browser-level write-token control.)

### JSON keys printed

Top-level: `url`, `expected`, `observed`, `csp`, `acao`, `origin`,
`base`, `answerUrl`, `sameOrigin`, `negativeControl`, `controls`,
`console`, `saveStates`, `commitDisabled`, `screenshot`, `cspBlockLeg`.

`observed`: `shape`, `passConditions`, `questionCount`, `loadPromise`,
`errorText`, `blockedHits`, `interstitial`, `passcodeFilled`,
`passcodeSubmitted`, `clicked`, `saveStateAfter`, `finalUrl`, `cspLeg`,
`negativeControl`, `controls`, `cspBlockLeg`.

`controls` (six controls): `tokenRequired`, `noSelf`, `ordinaryPage`,
`foreignOrigin`, `writeCredential`, `cspBlock`.

`cspBlockLeg`: `ran`, `url`, `questionCount`, `cspViolation`,
`cspViolationEvidence`, `blockedHits`, `saveState`, `answerLanded`,
`commitDisabled`, `shape`.

## The notify lane — the SHIPPED sidecar door (re-pointed 2026-12-17)

The fixture now wires the **shipped** notify door instead of a stand-in
manager: `daemon.standalone_public_lifespan._build_sidecar_message_lane`
(the real `PublicSurfaceMessageLane`) is built over the real instance
repository and the real enqueue-only queue service, and handed to the real
`BoardServiceShim` — the exact wiring the public-surface lifespan performs.

The **outermost** collaborator is the only doubled one:
`InstanceMessagingService.enqueue_message_job` is replaced (for the fixture
process only) with a recording double that

* records every call (instance id, source, idempotency key, message) —
  the harness reads it through the fixture-only route
  `GET /__fixture__/notify-lane`;
* runs the **shipped** G1 supersession fence (`refuse_if_superseded`);
* writes a **real** `job_queue_items` row through the shipped
  `JobRepository` insert path, so the **real** per-view cap
  (`evaluate_notify_cap`, built from the production
  `ENSEMBLE_LIVE_VIEW_NOTIFY_*` config) counts from real rows.

The cap object is the production one: the fixture builds
`LiveViewNotifyCapConfig()` (the production env-prefixed section) and hands
it to `LiveViewInteractiveService` exactly as the lifespan does.

## MA-9 — the fixture pins SQLite (never Postgres)

The public surface AUTO-DETECTS Postgres from the environment:
`daemon.ensemble_config.EnsembleConfig.load_or_create` reads
`POSTGRES_HOST` + `POSTGRES_DB` and persists `database="postgres"`
(`ensemble_config.py:212`), and
`daemon.standalone_public_lifespan._build_engine` then builds a Postgres
engine instead of the SQLite one (`standalone_public_lifespan.py:282-295`,
`:364-374`). The fixture builds its OWN file-backed SQLite engine, so
without a fence only the *ordering* of the fixture's own code kept it on
SQLite — an ambient `POSTGRES_*` would have pointed the lane under test
at a real database.

The fixture now defends itself in two layers, both **before** the
app/config is built:

1. **A per-variable env scrub.** `POSTGRES_HOST`, `POSTGRES_PORT`,
   `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_URL`,
   `DATABASE_URL`, `DATABASE_URL_SYNC`, `DATABASE_URL_ASYNC`,
   `DATABASE_URL_ADMIN` and the libpq `PG*` set are popped **one by one**
   (`_scrub_postgres_env`). NEVER a glob: `env -u POSTGRES_*` is a silent
   NO-OP in bash (bash does not glob env names), so a scrub that "names a
   family" removes nothing. The removed NAMES are printed in the banner
   (`QA_FIXTURE_SCRUBBED_ENV_VARS`); a value is never printed.
2. **An engine-backend assertion.** `_SqliteEngineGuard` wraps
   `create_engine` for the whole process, so EVERY engine the fixture
   provisions is checked with `engine.url.get_backend_name() == "sqlite"`;
   a non-SQLite backend **aborts the fixture** with a clear error. The
   fixture's own engine is asserted explicitly at its construction site.

The backend is then readable from the outside: the fixture prints
`db_backend=sqlite` to its log and exposes `db_backend` on
`GET /__fixture__/notify-lane`, and the harness's `fixtureDbBackendLeg`
asserts it is `sqlite`. A fixture that quietly served a real database
would make every other leg meaningless.

### Fixture-only control routes (NOT production)

| route | what it does |
| --- | --- |
| `GET /__fixture__/notify-lane` | the recording double's calls + count **+ `db_backend`** (the backend the fixture serves on — the harness asserts it is `sqlite`) |
| `POST /__fixture__/notify-lane/reset` | clear the recording double |
| `POST /__fixture__/creator-status` | set the creator instance's status (`completed` = terminal, `superseded` = a supersession record, anything else = idle + record removed) |
| `POST /__fixture__/cap/reset` | delete the view's notify-lane `job_queue_items` rows (reset the cap ledger) |
| `POST /__fixture__/cap/advance` | back-date the view's notify-lane rows (advance the rolling window) |

### The six notify contract legs

| leg | contract |
| --- | --- |
| `notifyCreatorQueuedLeg` | 200, `creator_signal: "queued"`, `job_id` present, `creator_instance_id` **absent**, and the double shows exactly one enqueue carrying the view id + creator id + `answer_set_hash` |
| `notifyDedupLeg` | an identical repeat answers 200 `notified: false` / `no_changes_since_last_notify` and enqueues **nothing** |
| `notifyCreatorTerminalLeg` | 200 `creator_signal: "queued"` + `job_id`, one NEW enqueue on the double (the `completed` revival leg — a `completed` creator is revived by the shared prelude, at FE parity; the door refuses only a deliberately `terminated` one; the fixture double does not run the prelude, so the status itself does not flip here) |
| `notifyCreatorSupersededLeg` | 503 `creator_instance_not_found` + `creator_instance_status: "superseded"`, no enqueue |
| `notifyCapLeg` | 5 distinct-hash notifies enqueue; the 6th answers 429 + `Retry-After` + `creator_signal: "capped"` and enqueues nothing |
| `notifyCapRollingWindowLeg` | after `cap/advance` rolls the window past the **shipped** `window_seconds` the 429 body reported, a 6th distinct-hash notify answers 200 `queued` with exactly one new enqueue and the dedup stamp still holding — the window is TRUE ROLLING |

Plus one **fixture-hygiene** leg (not a notify contract):

| leg | contract |
| --- | --- |
| `fixtureDbBackendLeg` | `GET /__fixture__/notify-lane` answers 200 with `db_backend: "sqlite"` — the fixture serves the write lane on its OWN file-backed SQLite, never on a Postgres backend an ambient env var could have selected (see MA-9 below) |

The four outcome legs drive the page's **own** endpoints with the page's own
`BASE` + write token (the negative control's pattern) so the server
contract is pinned deterministically; the DOM click path stays covered by
legs 11-13.

**Run the fixture fresh per harness run**: the fixture's database is
file-backed and survives the process, so a reused workdir carries
`last_notified_hash` (the notify button then starts disabled) and the
passcode row's ciphertext cannot be decrypted by a new Fernet key. Always
start with a fresh `--workdir`.

## The six controls

1. **no-transport-header** (`tokenRequired`): the same POST to
   `/answer` without `X-View-Write-Token` => `401
   {"error":"write_token_invalid"}` and the answer unchanged.
2. **no-`'self'`** (`noSelf` / `cspBlock`): the page served with
   `connect-src 'none'` => the browser blocks the save (console CSP
   violation naming the connect-src directive for the
   `/views/public/interactive/.../answer` (or `/state`) URL) and the
   answer does NOT land.
3. **ordinary published page** (`ordinaryPage`): a second HTML page in
   the reports root with an inline `<script>` setting
   `window.__ORDINARY_RAN = true`, fetched on the DIRECT lane
   (`/views/reports/<rel>`). Reports `{csp, scriptRan}`. Scoping
   observation, not a pass/fail gate — `sandbox allow-scripts` permits
   scripts (it does NOT block them); the same posture before and
   after (no `script-src`, no `connect-src`, NO nonce).
4. **foreign origin** (`foreignOrigin`): a SECOND tiny HTTP server on
   `port+1` (a page whose script fetches the interactive `/state`
   with the `X-View-Write-Token` header). The browser blocks it
   (preflight refused / no ACAO) => a console CORS error naming the
   endpoint; the fetch does not yield a usable response.
   `foreignOrigin: {blocked, evidence}`.
5. **write token required** (`tokenRequired`): same observation as (1).
6. **bearer-token-only write** (`writeCredential`): captures the
   on-the-wire request headers of the successful `/answer` request.
   `writeCredential: {tokenHeader, cookieHeader, authorizationHeader,
   observedHeaders, answerUrl, evidence}`. The grant cookie is
   path-scoped to the page (`Path=/views/public/reports/<rel>;
   HttpOnly; Secure; SameSite=Lax`), so the page's own fetch to
   `/views/public/interactive/...` must not carry it.

## Notes

* The harness kills only the browser it started, by PID — never a
  pattern match that could reach a live ensemble process.
* The fixture resolves the daemon package from ITS OWN worktree and
  asserts the resolved module paths; a fixture that silently served
  another tree's code would be worse than no fixture.
* Run the fixture with the environment scrubbed as shown above: the
  run never needs (and must never see) the live keys.
* The fixture's page carries the EXPECTED (fixed) CSP:
  `default-src 'none'; script-src 'nonce-<n>'; style-src 'nonce-<n>';
  connect-src 'self'; form-action 'none'; base-uri 'none';
  frame-ancestors 'none'` (no `unsafe-inline`, no `sandbox`). The
  harness asserts `connect-src 'self'` present, no `unsafe-inline`,
  no `sandbox`.
## SPA shell page (qa-detail-ux-browser)

The fixture now also publishes a second page rendered with the Angular
Q&A SPA shell at `QA_SPA_URL` (passcode `QA_SPA_PASSCODE`), in addition
to the legacy template page (`QA_URL` / `QA_PASSCODE`). The SPA bundle
must be built first:

    cd frontend && npm run build:qa-app

Evidence screenshots are written to `/home/nea/qa-detail-ux-evidence/`
(`qa-detail-ux-collapsed.png`, `qa-detail-ux-expanded.png`,
`qa-detail-ux-popup.png`, `qa-detail-ux-template.png`).

## SPA drive verdict (qa_write_path_harness.mjs)

The SAME harness drives both pages; the verdict adapts to the page it
loaded (detected via `[data-testid="question-card"]`):

- Template page (`QA_URL`): unchanged — shape `pass` with 28 template
  legs / 40 pass conditions, `.question` rendering, `__LOAD_PROMISE`,
  the csp-block sub-leg and the `#notify-btn` rule all gated.
- SPA page (`QA_SPA_URL`): the template-shaped gates do not apply and
  are re-derived or dropped — `questionsRendered` counts
  `[data-testid="question-card"]`; `answerSaved` is the SPA custom-answer
  save chip (the card debounces its save and flushes on blur, so the
  harness blurs then polls the chip); `loadPromiseSettled`,
  `notifyEnabled` and `cspBlockLegPassed` are dropped (the csp-block
  sub-leg is skipped on the SPA page, recorded with a reason); SPA legs
  (8) replace the 28 template legs; `cspShape` / `foreignOriginBlocked`
  stay gated on both pages. Exit 0 iff shape `pass`.
