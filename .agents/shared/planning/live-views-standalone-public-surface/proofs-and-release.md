# Proofs & Release — live-views standalone public surface (D7)

**Plan item:** ENSEMBLE-53 (`6c768cac-b7d9-4b96-868a-b214d44bf134`) · **Board:** `wi-d4cd7ddc` · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48`
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Date:** 2026-12-12
**Status:** PLAN ARTIFACT — nothing implemented, nothing staged, **NO promote**, NO live-install/systemd/DNS/ufw writes, NO port bindings.

## 0. Scope, inputs, fences

**This file holds three things and nothing else:** (A) the D7 proof matrix — eight legs; (B) the release mechanics for the staged cut; (C) the ceremony-packet specification. It does **not** restate the design and does **not** hold the implementation phases or the plan master — those live in `plan.md`, `phase-a-standalone-role.md`, `phase-b-main-fence.md` (other lanes). **Reference them by name; do not duplicate them.**

| input (read-only) | what this file takes from it |
|---|---|
| `architecture-recommendation.md` | §1 mechanism · §2 fence + refusal body · §3 must-not-start + version check · §4 unit + the two pipeline legs · §5 base-URL flip · §6 health spec · §8 stargate · §10 edge requirements · §11 ordering · §13 unverified |
| `route-surface-census.md` (+ `route-dump.md` / `.json`) | §5 main families · §6 negative-control sheet · §11 public allow-list · §12 deny-list |
| `public-path-scope.txt` | the edge route's scope copy source — **PROVISIONAL**, re-read at apply time (LEG 8) |

**Fences that bind this file.** Markdown only; no code; no commits; no live-install/systemd/DNS/ufw writes; no port bindings. **A fact not in the files read above is marked UNVERIFIED and left there** — the repo was not re-read to fill a gap.

**THE RAM-GUARD CLASS (board `wi-843aab02`).** A refusal by the fleet RAM guard during any leg is a **FINDING TO REPORT**, never a reason to fall back to per-file reads and never a reason to weaken the leg. One leg at a time.

**RECEIPTS.** A receipt describes the **state the action LEFT**, not the state it found. Each leg below states its receipt and its state-left.

---

# SECTION A — THE D7 PROOF MATRIX (eight legs)

## A.0 Matrix

| # | leg | what it proves | gate |
|---|---|---|---|
| 1 | the main refuses when configured, and still serves when not | the fence is **fail-closed and bidirectional** | blocks the promote |
| 2 | the standalone serves the public set and **nothing else** | the public surface's boundary | blocks the edge apply |
| 3 | foreign-origin / CORS on the standalone | **no CORS grant exists to give**; strike semantics intact | blocks the edge apply |
| 4 | end-to-end write flow on the new port, **browser-real** | the write path works in a product browser | blocks the edge apply |
| 5 | shared DB + shared version | a stale tree **refuses to serve** and stays alive; main-down is survivable | blocks the promote |
| 6 | boot/restart safety + failure isolation, **both directions** | neither process's death takes the other down | blocks the promote |
| 7 | the unit artifact | the dependency semantics are restart-together, **not** failure-coupled | blocks the promote |
| 8 | census-vs-edge-scope comparison | the edge route's scope **equals** the allow-list | blocks any apply (a disagreement ⇒ amend `e2715e7` first) |

## A.1 LEG 1 — THE MAIN REFUSES WHEN CONFIGURED, AND STILL SERVES WHEN NOT

| | |
|---|---|
| **Proves** | with the fence configured the main refuses the public family; with it absent the main behaves exactly as today. **Both directions — one direction proves nothing.** |
| **Method** | (A) start the main with the role set to `main-fenced`; request a public path. (B) restart the main with the role **absent**; request the same path. Expect (A) **410** + body `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` + `Cache-Control: no-store` + a **WARN** log line carrying `reason_token=LIVE_VIEWS_PUBLIC_SURFACE_FENCED`; (B) today's behaviour (the passcode-gated public path answers as it does now — **not** 410). Source: architecture §2 (the refusal router `daemon/routers/live_views_fenced.py`; the D4 fence file is `daemon/api.py`; the mount seam `_mount_live_views_surface`). The architect's body carries one extra key (`"role":"main"`) — assert the **three required keys** are present; an extra key is permitted. |
| **Negative controls** | (i) **absent config ⇒ NEUTRAL**: if the un-configured main also 410s, the resolver is not neutral ⇒ FAIL. (ii) **the fence must not kill the private lane**: a real-root private read (`/views/designer-artifact/<rel>`) still answers on the fenced main (the main keeps its own views surface). (iii) **the refusal is in the route table, not middleware**: a path under the namespace that matches no public route also 410s (the SPA catch-all must not answer `/views`-prefixed paths). |
| **Evidence** | status + headers + body of both requests; the main's WARN log line (one per refused request); the private-lane response. |
| **Receipt / state left** | the main running in the configured state, its log carrying the refusal token; then restored to the un-configured state. **No rows, no schema change, no config left pinned.** |

## A.2 LEG 2 — THE STANDALONE SERVES THE PUBLIC SET AND NOTHING ELSE

| | |
|---|---|
| **Proves** | the public process exposes the public family **and refuses every other family** — the boundary is the process's own route set, not the edge route. |
| **Method** | on `192.168.1.151:9850`: **positive** probes — `GET /views/public/board/index.html`; `GET /views/public/assets/mermaid/mermaid.min.js`; `GET|HEAD /views/public/{root}/{rel}` (gated page); `GET /views/public/interactive/{view_id}/state` and the `POST` `answer`/`commit`/`notify` siblings (401 `write_token_invalid` without the token). **Negative** probes — one per deny-list family (census §12), ready method+path each: admin UI `GET /index.html` · instance API `GET /api/instances` · job API `GET /api/jobs` · agents `GET /api/agents` · sources/schedules `GET /api/sources` · settings/DB `POST /api/database/switch` · snapshots `GET /api/snapshots` · skills `GET /api/skills` · notifications `GET /api/notifications/stream` · maintenance `POST /api/maintenance/checkpoint-cleanup/execute` · metrics `GET /api/metrics` · MCP `GET /api/mcps-gateway/machines` · prompts `GET /api/prompts/pending-count` · plane `POST /api/plane/sync/{project_id}` · auth `GET /api/auth/me` · docs/schema `GET /docs`, `GET /redoc`, `GET /openapi.json` · **direct non-public views lane** `GET /views/designer-artifact/<real-rel>` · direct mermaid `GET /views/assets/mermaid/mermaid.min.js` · **SPA catch-all** `GET /some-unknown-path` · **websocket** real upgrade handshake at `/api/mcps-gateway/ws` (registered only when `MCPS_GATEWAY_ENABLED=1`) · main health probes `GET /livez`, `GET /readyz` · metrics listener `GET /metrics` on the app port. |
| **Negative controls** | every family above **is** the negative control: the expectation is **404 (route absent) or 401/403 — never 200 with data**. The direct lane and the SPA catch-all are the two that can leak: the private catch-all matches `root_name="public"` ⇒ it would serve public content **without** the passcode gate (architecture §2). Two probes are **DECISION-NEEDED, not refusals**: `/views/livez` (public-marked; architecture §6 wants a truthful health route on the public listener, and the allow-list scope line covers only `/views/public`) and the infra probes `/livez`, `/readyz`, `/`, `/docs`, `/openapi.json` — record what the standalone actually serves and hand it to the Emperor (LEG 8's scope decision). |
| **Evidence** | a per-family status+body transcript; the standalone's own route inventory (the `[STARTUP-MANIFEST]` boot line, architecture §3) proving the started set equals the public allowlist. |
| **Receipt / state left** | the standalone running with the public family served; one throwaway view minted for the later legs. **No new rows, no schema change.** |

## A.3 LEG 3 — THE FOREIGN-ORIGIN / CORS LEG (on the STANDALONE)

| | |
|---|---|
| **Proves** | the standalone has **no CORS grant to give** (the deny posture is structural), no cookie the page's script can reach, and the passcode strike semantics are unchanged. |
| **Method** | (1) capture **full response headers for EVERY public response** — gated page GET + verify POST, board, mermaid alias, the four interactive endpoints, health — and grep for `access-control-allow-origin`, `access-control-allow-credentials`, `access-control-allow-methods`, `access-control-allow-headers`, `vary: origin`. Expect **neither ACAO nor ACAC anywhere**, and **no `vary: origin`** (it would betray a CORS layer in the stack). (2) preflight: `OPTIONS` on the interactive state endpoint with `Origin: null` **and** `Access-Control-Request-Headers: x-view-write-token`; repeat with `Origin: https://foreign.example`; run the same probe against the **main** on `127.0.0.1:9797` as the contrast. **Record the standalone's actual status — do not pre-write "405" or "404".** (3) `Set-Cookie` inventory over the same route set. (4) passcode strike semantics: the form field is **`code`, NOT `passcode`** — POST (a) a wrong code, (b) an empty code, (c) a **missing** field, (d) the correct code. |
| **Negative controls** | (i) the **main is the contrast**: its app-wide `CORSMiddleware` (`daemon/api.py:7642-7647`) stamps `access-control-allow-credentials: true` onto **every** response — including `/livez` and `/openapi.json` — with **no** ACAO; the pairing is inert there and can never be emitted on the standalone because the standalone does not mount that middleware. (ii) (a) a **wrong** code consumes **one** strike; (b) an **empty** and (c) a **missing** code consume **NO** strike (`presented = form.get("code")`, `daemon/routers/live_views.py:3020-3032` — the malformed form is mapped to the failure page **before** `verify()`); (d) success ⇒ **303** + a **path-scoped** `view_grant` cookie. **A rename of the field to `passcode` in the standalone would silently consume no strikes and break the gate.** (iii) the **only** cookie may be the path-scoped `view_grant` (`_grant_cookie_path`, `daemon/routers/live_views.py:1793`) — **no** `Path=/`, **no** prefix-wide `Path=/views/public`, **no** `Domain=` ⇒ the page's own `fetch()` never carries it. |
| **Evidence** | header dumps for every public route; the two `OPTIONS` transcripts + the main's contrast; the `Set-Cookie` inventory; the three strike transcripts **plus the strike counter's before/after on the row** (a strike not visible in the counter is not proven); the granted page's headers. |
| **Receipt / state left** | **one strike consumed** on a **dedicated throwaway view**; the grant cookie for that view; the standalone otherwise unchanged. **The browser-side conclusion is NOT curl-provable** — a curl result must never be presented as proving browser behaviour (the blocking path is the browser's CORS algorithm). The browser half is LEG 4's harness. |

## A.4 LEG 4 — THE END-TO-END WRITE FLOW ON THE NEW PORT (browser-real)

| | |
|---|---|
| **Proves** | the write path works **in a real browser against the real service on 9850** — GET the gated page, take the token **FROM THE PAGE BODY**, POST, read state, reload, watch it persist, commit **409** → answer → commit **200**, and **no token in any URL**. |
| **Method** | **USE THE FIX LANE'S HARNESS AS-IS**, at the path+commit it committed — **do not write a second harness** (two harnesses from one brief share one blind spot). **STEP D7.4-A — OBTAIN THE PATH+COMMIT FROM THE FRONT DOOR (owner: the fix lane; blocks this leg AND the release cut):** (1) the fix lane pushes `sonic/iqa-harness` (and its siblings) to the remote; (2) the owner lands a **review** of the tip **at that moment** against the harness's own README contract; (3) the reviewed commit is **merged into `feature/live-views-standalone-public-surface`**; (4) the lane records the **reviewed MERGE sha** — the merge sha is the durable value; the branch tip is only a moving candidate. |
| **Measured (2026-12-12, this lane)** | harness branch `sonic/iqa-harness` — **LOCAL ONLY, not pushed**; tip `2baa40381` *"test(browser): interactive Q&A write-path harness + real-routers fixture"*; files `tests/browser/qa_write_path_harness.mjs` (721 lines), `tests/browser/serve_qa_fixture.py` (388), `tests/browser/README.md` (154). Contract is env-only: `QA_URL`, `QA_PASSCODE`, `QA_EXPECT` (`pass`/`fail`), `QA_OUT_DIR`, `QA_CDP_PORT`, `QA_TIMEOUT_MS`, `CHROME_BIN`; Node ≥ 22 (global `WebSocket`/`fetch`, zero npm deps); Playwright-vendored Chromium; exit 0 iff the observed shape matches `QA_EXPECT`. Sibling fix-lane branches (all local only): `sonic/iqa-csp` @ `96ca40467` (per-page CSP + the ROOT guard, reports only), `sonic/iqa-guidance` @ `445fdb334`, `sonic/iqa-fence` @ `bdc2ee24e`. **The tips MOVE** — re-read them at merge time; never trust this snapshot. |
| **Negative controls** | (i) **the harness must have gone RED**: run it on the **pre-fix** tree with `QA_EXPECT=fail` and archive the output — the FAIL shape is *"Failed to load state"* and/or a console CORS/preflight/CSP error naming `/views/public/interactive/…`. A harness that has never gone RED proves nothing. (ii) **the token-absence assertion** is independent of the harness: the browser's request capture must show **no token and no passcode** in any request line, `Referer`, `Location`, or page link. (iii) an **in-process client passes while the opaque-origin feature is broken** — that is how the Emperor's two live bugs survived ⇒ a passing curl is not evidence. |
| **Evidence** | the negative-control (RED) output; the PASS JSON summary — (1) the page rendered its questions, (2) `globalThis.__LOAD_PROMISE` resolves, (3) **no** console entry matching `blocked by CORS policy\|ERR_FAILED\|Content Security Policy` for the page's own interactive endpoint, (4) the required answer flipped to `saved`, (5) the commit button enabled; the screenshot PNG; the correlated token-absence result. The harness's summary extra fields (`csp`, `acao`, `console`, `saveStates`, `commitDisabled`, `screenshot`) are the receipt. |
| **Receipt / state left** | one committed answer from the browser-driven run; a screenshot on disk; the fixture server stopped. **Scope limit stated:** the harness proves the **browser shape**; LEG 4's protocol steps and LEG 3's header/strike halves are separate evidence — neither substitutes for the other. |

## A.5 LEG 5 — SHARED DB + SHARED VERSION

| | |
|---|---|
| **Proves** | the standalone **refuses to serve a stale tree**, **stays alive**, and **keeps serving when the main is down**. |
| **Method** | a startup check (or test) comparing the standalone's `__version__` (`daemon/__init__.py:3`) against the **main's `/livez` version** (`daemon/api.py:8014-8028`) on `127.0.0.1:9797`, **plus** the local network-free **inode-vs-release-pointer** check the daemon already has (`daemon/__main__.py:733-739` → `daemon/services/release_pointer_check.py`). There is **no** automatic DB schema-version guard at boot, so version equality is the only available parity proxy — equal versions ⇒ the same migration set ⇒ the same schema (architecture §3). |
| **Negative controls** | (i) **mismatch ⇒ 503 `stale-version` at the REQUEST level**, the process **STAYS ALIVE**, and the log shouts `[LiveViews] stale-version self=<v> main=<v>` — **do NOT exit** (exiting turns a skew into an outage the unit may not promptly clear). Assert the unit did **not** restart (no `RestartPreventExitStatus` trigger, no new boot). (ii) **main down ⇒ the standalone keeps serving** (health `200` with `main_reachable:false`; the public page still answers) — the standalone holds its own DB handle and must not depend on the main's liveness. (iii) **DB unreachable ⇒ 503 `db-unreachable`** (fail closed: passcode verification cannot proceed). |
| **Evidence** | the skew transcript (503 + process alive + the loud log line + the unchanged PID), the main-down transcript, the health body. |
| **Receipt / state left** | the main stopped and restarted; the standalone alive and serving; a stale-version state exercised and then cleared. |

## A.6 LEG 6 — BOOT/RESTART SAFETY AND FAILURE ISOLATION, BOTH DIRECTIONS

| | |
|---|---|
| **Proves** | killing either process leaves the other serving, and each recovers on restart. |
| **Method** | (a) stop the standalone → the main still serves privately (probe `127.0.0.1:9797` `/livez` and a private views read); (b) stop the main → the standalone still serves publicly (`GET /views/livez` → 200 `serving` on `192.168.1.151:9850`); (c) restart each → it recovers (the main's start pulls the views unit in through the `.wants` link). |
| **The cgroup distinction, stated plainly** | the boot sweep reaps only processes **in the same cgroup** whose starttime is older than its own (`daemon/services/boot_subprocess_sweep.py:31-49`, `:469`). ⇒ **mutual reap is structurally impossible ONLY for a SEPARATE systemd unit.** A **hand-started standalone from a daemon-child shell inherits the main's cgroup and IS reapable** — it is **not** equivalent to a unit. The unit is therefore the only supported start path, and the unit pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` as belt-and-braces (architecture §3). |
| **Negative controls** | (i) read `/proc/<pid>/cgroup` for both processes and **assert the cgroups differ** — the isolation claim is cgroup-scoped, and a shared cgroup makes LEG 6(a) vacuous; (ii) assert the main's boot did **not** reap the standalone (no orphan recorded by the sweep). |
| **Evidence** | the four transcripts (before/after each kill) + the cgroup read. |
| **Receipt / state left** | both processes running after the restart; nothing else changed. |

## A.7 LEG 7 — THE UNIT ARTIFACT LEG

| | |
|---|---|
| **Proves** | the unit file is well-formed and its dependency semantics give **restart-together WITHOUT failure coupling**. |
| **Method** | `systemd-analyze verify <unit file>` (offline). Dependency semantics: `After=network-online.target ensemble-main.service`; `Wants=network-online.target`; **`PartOf=ensemble-main.service`**; `[Install] WantedBy=ensemble-main.service`. **`Requires=` / `BindsTo=` are REJECTED** — they propagate main **FAILURE**, so the public surface would die with the main (the opposite of the goal). |
| **STATE PLAINLY** | **THE UNIT IS AN ARTIFACT AND IS NOT INSTALLED ON THE LIVE HOST.** The unit-level failure isolation is **ARGUED from the dependency semantics, NOT EXERCISED** (architecture §13.8 — the exact `PartOf`/`Wants` propagation on the host's systemd version is documented semantics). A packet that implies a unit was exercised is a lying packet. |
| **Negative controls** | (i) the shipped artifact must be shown to contain **no `Requires=` and no `BindsTo=`** — a review that would accept them proves nothing; (ii) the two **pipeline legs** this needs: a **preflight that the `.wants` symlink exists** (a missing `enable` silently skips the views unit on every promote) and a **SECOND hand-back leg probing `192.168.1.151:9850`** — the existing verifier probes `localhost` (`lib.sh:6343`, `:6508`, `:6623`), so a **LAN-bound unit is invisible to it**. |
| **Evidence** | the `systemd-analyze verify` transcript; the unit-file diff (no `Requires`/`BindsTo`); the two pipeline legs' diffs. |
| **Receipt / state left** | the unit file present in the branch and the two pipeline legs merged; **nothing installed on the host**. |

## A.8 LEG 8 — THE CENSUS-vs-EDGE-SCOPE COMPARISON (A GATE)

| | |
|---|---|
| **Proves** | the edge route's scope **equals** the census allow-list. **A disagreement means the edge commit `e2715e7` IS AMENDED BEFORE ANY APPLY.** |
| **Method** | compare the census allow-list (`public-path-scope.txt` — **one line: `/views/public`**; census §11) against the edge lane's **seven live OpenAPI paths**, all under `/views/public`: `{root_name}/{rel_path}` GET/HEAD/POST · `board/index.html` · `assets/mermaid/mermaid.min.js` · `interactive/{view_id}/state` GET · `interactive/{view_id}/answer` POST · `interactive/{view_id}/commit` POST · `interactive/{view_id}/notify` POST. **Token rotation has NO HTTP path at all** — the `view_qa*` tools are absent from the OpenAPI and from the daemon source ⇒ excluded by construction. |
| **Negative controls** | (i) **re-run the comparison against the LIVE OpenAPI at apply time** — the edge lane's earlier observation came from a **stale checkout** and is not evidence; (ii) the scope file is **PROVISIONAL** (being restructured to path prefixes only) ⇒ its content is re-read at the apply, not taken from this document. |
| **Result (measured 2026-12-12)** | **PASSED** — the census's 11 route entries under `/views/public` collapse to **exactly** the seven unique path templates, one-for-one ⇒ **no amendment to `e2715e7` is required on scope grounds**. The three named differences are **count-basis only**: (a) probe accounting — the census's "21 public-candidates" include **10 public-marked infrastructure probes OUTSIDE `/views/public`**; (b) `HEAD` counted as separate route objects (mermaid idx 266, board idx 268) vs methods on the edge set; (c) parameter spelling `{rel_path}` vs `{rel_path:path}`. **Stale-premise correction:** the earlier "the scope file still heads `view.ensem.dev -> 192.168.1.151:9797`" claim is **STALE** (architect §10 `:302`); the file is already one prefix line (14 bytes; sha256 `f6bc7498…`), and the hostname→backend mapping (intended backend `192.168.1.151:9850`) now lives in `public-path-scope.README.md` — **context only**, whose copy rule forbids copying it into the route. |
| **Evidence** | the two path lists side by side; the diff (empty); the recorded edge commit sha. |
| **Receipt / state left** | the comparison recorded in the ceremony packet; **no amendment** to `e2715e7`; **nothing pushed**. |

---

# SECTION B — RELEASE MECHANICS

**The slot is resolved AT PUSH TIME — no version is named in this file by design.** (1) `git tag --list 'v0.32.*' --sort=v:refname` → take the **first free** number in that line, version-sorted; **v0.32.63–68 are held by other lanes** (measured at base `56de0a81`) — the operator takes what is free **at that moment**. (2) The cut MUST carry the fix lane's **reviewed MERGE sha** — **a release may not be cut from a tree lacking the reviewed commit** (hard precondition, no exception path; the tips in A.4 are a moving snapshot, the merge sha is the durable value). (3) Bump the four carriers + optional CHANGELOG: `pyproject.toml:3`, `daemon/__init__.py:89-92`, `tests/test_api.py:94-97`, `uv.lock:99-109`. (4) Verify the tag is **absent immediately before creation** (a slot taken mid-cut invalidates the cut — re-resolve, never force); annotate; push with an **explicit refspec** (`git push origin <sha>:refs/tags/<slot>`) — **never `--tags`**, **never force-push**. (5) **STAGE ONLY, NO PROMOTE** — staging never flips `current`. (6) **Stage freshness guard:** a clean tree whose HEAD is exactly `origin/latest`, and `git describe --tags --exact-match HEAD` == `VERSION` exactly (`stage.sh:203-204`, else exit 78). (7) The **route's PUSH** is gated on the **Emperor's credential ruling**; the **route's APPLY** is the production act (**manual `kubectl apply`** — the repo has **no CI / ArgoCD / Flux**) and waits for **the release promoted AND `192.168.1.151:9850` answering** — applying early makes `/views/public` answer **503**. (8) The release also carries the **two pipeline legs** of LEG 7 (`.wants` preflight + the LAN-IP hand-back leg). Precedent: `docs/guidelines/guideline-ephemeral-split.md:218`.

---

# SECTION C — THE CEREMONY-PACKET SPEC

## C.1 CONTENTS LIST (each item with its source)

| # | packet item | value / how it is filled | source |
|---|---|---|---|
| 1 | **target** | the release to be promoted — the **slot resolved at push time** + the tag sha it was cut from | §B |
| 2 | **rollback candidate** | the previous release the flip can walk back to. House rule: the rollback target is **TWO-source** — `OLD_CUR` captured at flip-prep (`promote.sh:606`) is the live-run primary; `journal.previous` is **not** it (forward-semantic ⇒ an N-2 walk after halt→rollback→re-promote). Old-format txn / JSON-null `in_flight` ⇒ **HALT-FOR-HUMAN**, never a guessed target | `scripts/upgrade/promote.sh:606` |
| 3 | **db_preflight** | the boot DB preflight: PG-unreachable boot exits **75**, a credential refusal exits **78** (`daemon/__main__.py:63-90`); the provenance-aware resolver `_preflight_pg_url` (`:101-131`) targets **exactly** the DB the daemon would use; the URL is built with `URL.create` — **never an f-string** (a password containing `@` corrupts the host ⇒ a false exit 75). `RestartPreventExitStatus=78` on the unit ⇒ a refuser is not looped. **Both processes run it** — the standalone is not exempt | `daemon/__main__.py:63-131` |
| 4 | **rider disclosure** | the explicit list of what rides along in the same window and is **not** the release: the five ufw allow rules, the edge route **APPLY**, the base-URL flip, the `www` privatisation, the DNS record. Each rider names its owner, its order, its rollback, and **what it does to the public surface while mid-flight**. An undisclosed rider is a rider that surprises the Emperor | §C.2, §C.4 |
| 5 | **attempt / void ledger** | every attempt: number, operator, timestamp, outcome (promoted / halted / voided), and the **void reason**. A voided attempt stays in the ledger; it is never overwritten — the durable history is appended, never rewritten | release owner |
| 6 | **ids + edge commits** | ENSEMBLE-53 `6c768cac-b7d9-4b96-868a-b214d44bf134`; the data-center-scripts project `d5ef370a-d517-476e-9cbd-ce59b7229e8c`; the edge route commits **`e2715e7`** (the path-scoped `view.ensem.dev` route → `192.168.1.151:9850`, + its companion 301) and **`6cfddf6`** (the `www` `/views/public/*` re-point) — **SEPARABLE**; **plus the route commit sha once it exists** (the packet references it once the edge lane lands it) | edge lane |
| 7 | **scope-comparison result** | **PASSED** (LEG 8) — the census's 11 entries under `/views/public` collapse to the edge lane's **seven** path templates ⇒ **no amendment** to `e2715e7` on scope grounds; the three differences are count-basis only | census §11 + LEG 8 |
| 8 | **fix-lane reviewed merge sha** | the **reviewed MERGE sha** of the harness + sibling merges (STEP D7.4-A) — the durable value the cut carries and the packet records | LEG 4 |
| 9 | **public-surface contract clause** | the standalone's public role serves **the public set AND NOTHING ELSE, WITH NO CORS STACK**; the interactive page has a **real origin**; its writes carry **only the per-view bearer token** | architecture §1/§2/§7 + LEG 2/LEG 3 |
| 10 | **passcode-grant semantics** | the `view_grant` cookie is **path-scoped to the exact public view URL** (`_grant_cookie_path`, `daemon/routers/live_views.py:1793`); a strike is consumed **only on a real compare attempt** — a missing/non-string `code` maps to the failure page **before** `verify()` (`:3020-3032`); a wrong code consumes one strike; success ⇒ **303** + the grant cookie (`:2773`, `:2885`) | LEG 3 |
| 11 | **stargate compatibility finding** | **ENSEMBLE-26: compatible, no rework — in both worlds** (the private-LAN world and the internet-scoped world). A relay changes the **bind** and possibly the **CORS allow-list** — **configuration, not code** — subject to **four conditions**: (a) preserve the **XFF topology** and the **Host/Origin anchor set**; (b) **no auth proxy** interposed on the public lane; (c) **no rewriting** of the opaque-origin POST; (d) **forward the write token unchanged** | architecture §8 |
| 12 | **TLS requirement line** | the origin certificate is cert-manager `Certificate/gateway/ensem-dev-cert` — **Let's Encrypt ACME**, **dns01** via a **Cloudflare API token**; SANs `*.ensem.dev` — a **single-label wildcard** covering `view.ensem.dev` and **NOT two-label names**; live `READY=True`, `notAfter` 2027-02-25, `renewalTime` 2027-01-26, auto-renewed ⇒ **NO new certificate work is owed**; the zone's **SSL MODE is a DASHBOARD fact the Emperor must confirm** (the repo shows only that **Full (strict)** is satisfiable); **renewal fragility**: DNS-01 rides entirely on the `cloudflare-api-token` Secret and a cert-manager **`CleanUpError` against the Cloudflare API is on record 2026-10-17** | edge lane's cert read |
| 13 | **D4 fence file name** | **`daemon/api.py`** — where the fence is mounted (the `_mount_live_views_surface` seam). The refusal router itself is a **new module**, `daemon/routers/live_views_fenced.py` | architecture §2 |
| 14 | **standalone env / limits posture** | **no `launcher.sh`**, **no `EnvironmentFile=`**, an **explicit per-variable env allow-list** (scrub **per variable by name** — `env -u POSTGRES_*` is a silent no-op), `MemoryHigh=1G` / `MemoryMax=1600M` / `CPUQuota=200%`, and a **single uvicorn worker** (N workers ⇒ effective rate-limit capacity N×5) | architecture §4/§7 |
| 15 | **what was NOT verified** | the named list — §C.5 | this file |

## C.2 THE ORDERING GATES

| # | act | owner | gate (what must be true first) | if broken |
|---|---|---|---|---|
| G1 | **route PUSH** | edge lane | the **Emperor's credential ruling** | an unauthorised write to a shared repository |
| G2 | **release PROMOTED** | operator | §B's preconditions; the promote completes; the main's boot log shows the new base with its source tier | — |
| G3 | **route APPLY** (`kubectl apply`) | edge lane + operator | **G2 AND `192.168.1.151:9850` answering** (a real `GET /views/livez` → 200 `serving` **from the LAN address**, not `localhost`) | applying early makes `/views/public` answer **503** |
| G4 | **base-URL flip** | operator | **the edge answers** (G3 landed) | minted links stay on `www` ⇒ well-formed 410s |

**The flip is a config edit PLUS A MAIN DAEMON RESTART PERFORMED AT THE CEREMONY** — `config.auth.live_view_external_base_url_fallback` is copied **one-shot at lifespan** (`daemon/api.py:4015-4018`, logged `:4030-4035`) and is not re-read per request ⇒ **a restart is part of the flip, and a restart is a production act, not a lane's.** The flip's target value is the single key **`live_views.external_base_url`** → `https://view.ensem.dev`; the **evidence of record is the boot log** (`[LiveViews] role=… external_base_url=… source=…`), never the file, and the tripwire token `LIVE_VIEWS_MINT_BASE_MISMATCH` fires loudly-but-not-blocking on divergence.

## C.3 THE EMPEROR'S RESERVED DECISIONS

| # | decision | measured context carried into the packet |
|---|---|---|
| (i) | the **bind** of the standalone | the **port is settled at 9850**. The **bind is recommended as the LAN address `192.168.1.151`** (the edge is a remote Envoy reaching this host as a LAN peer; a `127.0.0.1` bind is unreachable by it). **A public bind is the Emperor's call.** |
| (ii) | the **MOMENT** of the base-URL flip | G4 (§C.2) — after the edge answers, with a main restart in the same window. |
| (iii) | whether the **public surface is exactly the census allow-list** | the allow-list is **one line**: `/views/public` (`public-path-scope.txt`; census §11). LEG 8 is the gate on this decision; the file is **PROVISIONAL** ⇒ re-read at apply. |
| (iv) | what happens to **public consumers of `www.ensem.dev`** when it goes private | **MEASURED:** it is safe from a **by-name** request **only because the name does not resolve publicly**. A client that **names the host itself is NOT stopped by DNS** — it reaches the origin by IP+SNI. The packet must not claim DNS alone removes the surface. |

## C.4 THE OPERATOR ACTS

| act | owner | detail |
|---|---|---|
| **five ufw per-node allow rules for `9850/tcp`** | operator | `ufw` **default-denies incoming** and allows `9797` **only** from `192.168.1.101-105` (plus `22`); there is **no wildcard-port rule** ⇒ `9850/tcp` needs **five per-node rules**. Reachability of `9850` is therefore the **cluster nodes' egress** (where the Envoy pods live) **plus loopback** — `192.168.1.151` need not be publicly routable. **The five node IPs are NOT enumerated anywhere in the repo ⇒ the source range is an EXTERNAL, OPERATOR-SUPPLIED input (UNVERIFIED-by-repo). Do not invent the addresses.** |
| **the fleet RAM reservation-ledger pre-registration** | operator | **THE POOL LEAKS** (anomaly **`7f67bd1a`**): `fleet_reserved_bytes` grew **2,968,272,896 → 3,236,708,352** and `fleet_remaining_bytes` fell while only **three** exec units were live and host `MemAvailable` **ROSE** to **9,228,596 kB** — reservations for units whose cgroup vanished are **never released**. **BUT the ledger is in-memory only and dies with the daemon** (`daemon/services/ram_guard/budget.py:288-313`; `reset()` has no boot-time caller) ⇒ the ACTUAL lever for a long-lived service is the **unit's own kernel cgroup `MemoryMax` cap** — **a ledger pre-registration API DOES NOT EXIST; never instruct an owner to call something that is not there.** Size `MemoryMax` from the measured first-boot RSS + headroom and **MEASURE at the first boot** (the standalone's RSS under the slim lifespan is UNVERIFIED). Sequence the standalone's first boot **after** the fix lane's fan-out drains (same pool). |
| **the pfSense WAN source-rule question** | operator / Emperor | whether a non-Cloudflare external source is admitted to the origin on WAN `:80`/`:443` — the perimeter half of the `www` privatisation. **Name the choice; do not make it.** |

## C.5 WHAT WAS NOT VERIFIED (the named list)

1. The **five cluster node IPs** for the ufw rules — not enumerated in the repo (operator-supplied).
2. The **standalone's RSS** under the slim lifespan — the `MemoryHigh/MemoryMax` sizing is inferred from the full-lifespan estimate.
3. The **exact `PartOf`/`Wants` propagation** on the host's systemd version — documented semantics, **not exercised** (the unit is an artifact, not installed).
4. The **XFF append-vs-overwrite topology** at the edge — "pin at ceremony, don't assume" (`docs/runbooks/live-view-passcode-deployment.md` §3.4-X).
5. The **zone's SSL MODE** — a Cloudflare **dashboard** fact the Emperor must confirm; the repo establishes only that **Full (strict)** is satisfiable.
6. The **fleet RAM ledger's pre-registration surface** — **none exists** (in-memory, per-daemon, no CLI, no cross-process surface).
7. The **route commit sha** for the edge apply — it does not exist yet; the packet records it once the edge lane lands it.
8. The **fix lane's reviewed MERGE sha** — the harness exists (`sonic/iqa-harness` @ `2baa40381`, local only, not pushed, not reviewed, not merged); the durable value is the merge sha (STEP D7.4-A).
9. Whether the **standalone serves the infra probes** (`/livez`, `/readyz`, `/`, `/docs`, `/openapi.json`) and `/views/livez` — the allow-list scope covers only `/views/public`, while the health spec wants a truthful public health route. **DECISION-NEEDED** (LEG 2), carried to the Emperor with (iii).
10. The **token entropy** of the per-view write token — the fix lane's service owns it.
