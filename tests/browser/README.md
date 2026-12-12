# Browser harness — interactive live-view (Q&A) write path

A real-browser harness for the interactive Q&A page's write path, plus a
fixture server that publishes ONE such page through the REAL daemon
routers and REAL services.

The harness drives headless Chromium over the DevTools protocol: it
passes the passcode interstitial, waits for the question page, clicks a
required answer and reads the commit button. It prints ONE JSON summary
and exits `0` iff the observed shape matches `QA_EXPECT`.

| file | what it is |
| --- | --- |
| `qa_write_path_harness.mjs` | the harness (Node ≥ 22, ZERO npm dependencies) |
| `serve_qa_fixture.py` | the fixture server (real routers + real services) |
| `README.md` | this file |

## Requirements

* **Node ≥ 22** — the CDP client uses the global `WebSocket` and
  `fetch`; there is no `package.json` and no dependency to install.
* **Chromium** — the Playwright build already vendored on this host:
  `~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome`
  (override with `CHROME_BIN`).
* **Python** — the repo's own venv interpreter, used ONLY for the
  fixture server.

No other configuration is required: the URL and the passcode are
arguments, never hardcoded.

## Commands

### 1. Start the fixture (it prints the two values the harness needs)

```sh
cd /home/nea/ensemble-src-wt-iqa-harness && env -u OPENAI_API_KEY -u SYSTEM_ENCRYPTION_KEY -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python tests/browser/serve_qa_fixture.py --port 9899
```

```
QA_URL=http://127.0.0.1:9899/views/public/reports/qa-fixture.html
QA_PASSCODE=<6 characters>
QA_VIEW_ID=<view id>
QA_FIXTURE_WORKDIR=/tmp/iqa-fixture-…
QA_FIXTURE_CORS_ALLOW_ORIGINS=https://www.ensem.dev
QA_FIXTURE_MODULE daemon=/…/daemon/__init__.py
…
```

### 2. Run the harness

```sh
cd /home/nea/ensemble-src-wt-iqa-harness && QA_URL="http://127.0.0.1:9899/views/public/reports/qa-fixture.html" QA_PASSCODE="<from step 1>" QA_EXPECT=fail QA_OUT_DIR=/tmp/iqa-shots node tests/browser/qa_write_path_harness.mjs
```

Exit `0` ⇔ the observed shape matches `QA_EXPECT`; a mismatch exits
non-zero and prints the deciding evidence on **stderr** (stdout carries
the JSON summary and nothing else).

## Environment contract

| variable | meaning | default |
| --- | --- | --- |
| `QA_URL` | the page URL to drive (**required**) | — |
| `QA_PASSCODE` | typed into the interstitial's `#code` field | `""` |
| `QA_EXPECT` | `pass` \| `fail` — the shape a zero exit demands | `pass` |
| `QA_OUT_DIR` | screenshot directory | `/tmp` |
| `QA_CDP_PORT` | DevTools port | `9333` |
| `QA_TIMEOUT_MS` | per-step timeout | `30000` |
| `CHROME_BIN` | browser binary override | the Playwright chromium-1223 build |

**The split lane points `QA_URL` at its own port** — the harness holds
no URL, port or passcode of its own, so the same script proves the
split surface by changing the env, not the code.

## The two shapes

**PASS** (`QA_EXPECT=pass`) — all of:

1. the page rendered its questions (`.question` count ≥ 1);
2. `globalThis.__LOAD_PROMISE` exists and resolves;
3. **no** console entry matching
   `/blocked by CORS policy|ERR_FAILED|Content Security Policy/` for the
   page's own `/views/public/interactive/…` endpoint;
4. clicking a required single-choice option flipped that question's
   save-state to `saved`;
5. the commit button became enabled once every required answer was
   saved.

**FAIL** (`QA_EXPECT=fail`) — the page's error div says
`Failed to load state` and/or a console CORS / preflight / CSP error
names the `/interactive/` endpoint.

A PNG screenshot is written into `QA_OUT_DIR` either way.

The JSON summary carries: `url`, `expected`, `observed` (shape, the five
pass conditions, the load promise, the error text, the blocked
console hits), `csp` (the CSP of the page's own document response),
`acao` (the `Access-Control-Allow-Origin` seen on the interactive
endpoint's responses), `console`, `saveStates`, `commitDisabled` and
`screenshot`.

## What the fixture serves (and why it is real)

The fixture is NOT a mock server. It wires:

* `daemon.routers.live_view_interactive.build_router()` — the write
  lane — **included FIRST** (Starlette is first-match-wins and the
  live-views catch-all `/views/public/{root}/{rel}` would otherwise
  swallow `/views/public/interactive/…`);
* `daemon.routers.live_views.build_router()` — the read lane, the
  passcode interstitial and the verify (POST) lane;
* `daemon.services.live_view_interactive_service.LiveViewInteractiveService`
  on a **file-backed** SQLite engine (never `:memory:` — the service
  opens a new connection per call);
* `daemon.services.live_views.LiveViewsService` with the `reports` root
  pointed at a TEMP directory;
* `daemon.services.view_passcode_service.ViewPasscodeService` (rows,
  grant cookie, audit) on the same engine;
* `daemon.services.live_view_qa_render.render_interactive_page` — the
  exact page bytes the `view_qa_publish` tool ships.

It seeds ONE view with two questions (a **required** `single` with a
recommended option and an **optional** `text`), renders the page,
writes it atomically into the reports root, mints a passcode and prints
`QA_URL` / `QA_PASSCODE`.

The app carries the **live app-wide CORS posture**
(`allow_origins=["https://www.ensem.dev"]`, `allow_credentials=True`,
`allow_methods=["*"]`, `allow_headers=["*"]`) so the proof runs WITH
the restrictive posture present — a permissive fixture would hide the
defect this lane exists to catch.

Safety: the fixture never touches the live daemon, the live database
or the live encryption key — the passcode cipher is built on a freshly
generated Fernet key, and the database + reports root are temp files
removed on exit.

### Diagnostic escape hatch

`--cors-allow-origin` (repeatable) overrides the CORS allow-list. The
**default is the live posture**; the override exists only so a
developer can see what a passing run looks like (e.g.
`--cors-allow-origin null`, the opaque origin a sandboxed page
carries). The proof runs with the default.

## Notes

* The harness kills only the browser it started, by PID — never a
  pattern match that could reach a live ensemble process.
* The fixture resolves the daemon package from ITS OWN worktree and
  asserts the resolved module paths; a fixture that silently served
  another tree's code would be worse than no fixture.
* Run the fixture with the environment scrubbed as shown above: the
  run never needs (and must never see) the live keys.
