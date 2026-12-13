# Review: phase A standalone PERIMETER (wrapper, unit, refusal fence, tool edits) — ENSEMBLE-53

## VERDICT: APPROVED-WITH-CONDITIONS

Not REJECTED: the fence module and its tests are sound, the wrapper's role guard is exact, and
the one true bypass of the allow-list (F-1) does not fire on the live releases layout.
But F-1 is a real hole in contract (a) in a layout the wrapper itself accepts, silently, and
the obvious runtime check for it is a false negative. F-1 must be closed in the follow-up code
commit, before this unit is applied anywhere.

| | |
|---|---|
| Commit (start) | `8d65ef985913331b15a45b341170928c193e1ee5` — branch `feature/live-views-standalone-public-surface`, tree clean |
| Commit (end) | `8d65ef985913331b15a45b341170928c193e1ee5` — unchanged, tree clean before this report file. **NOT STALE.** |
| Worktree | `/home/nea/ensemble-src-wt-live-views-standalone-public` |
| Mode | Direct read-only review under the commission's explicit no-spawn / no-council constraint (a departure from my default dispatch mode). No daemon booted, the wrapper not run, no test executed. ~10 tool rounds of the ~250 budget. |
| Artifact | This file is the ONLY write. It is UNTRACKED in the lane worktree: `.agents/reviewer/RESULTS/` is not git-ignored, so `git status` is no longer empty there. Commit it as a review artifact or remove it — do not let `git add -A` sweep it silently into the code follow-up. |

Count: 1 critical, 5 warnings, 6 suggestions.

---

## BLOCKING

### F-1 🔴 The frozen entry re-loads `.env` from the binary's own directory — bypasses the allow-list in the flat layout

The wrapper's mechanism is sound on its own: the `.env` load runs in a SUBSHELL that emits only
allow-listed, non-empty names (`scripts/systemd/ensemble-views:202-237`, the emit at `:231-235`),
the parent reads those lines into `CHILD_ENV` (`:239-243`), and the child is exec'd with an empty
environment plus that array:

```bash
:343    env -i "${CHILD_ENV[@]}" "$BIN" &
```

But the wrapper then runs the SAME frozen artifact as the main (`:279 BIN="$(resolve_binary)"`),
and that artifact's entry point loads a `.env` itself (`run_app.py:11,17-31`):

```python
app_dir = os.path.dirname(sys.executable)
env_file = os.path.join(app_dir, '.env')
if os.path.isfile(env_file):
    ...
    if '=' in line:
        key, value = line.split('=', 1)
        ...
        # Only set if not already set (env vars take precedence)
        if key not in os.environ:
            os.environ[key] = value
```

`resolve_binary` accepts two layouts (`launcher.sh:5853-5873`): `<INSTALL_DIR>/current/ensemble-prod`
(releases layout) and the flat `<INSTALL_DIR>/ensemble-prod`.

- **Releases layout (live):** the binary's directory is `releases/<v>/`, where no `.env` lives →
  the block is a no-op → the allow-list holds. *(Not verified on the live host — see UNVERIFIED U-3.)*
- **Flat layout:** the binary sits beside `INSTALL_DIR/.env` → the daemon loads EVERY key the wrapper
  dropped — the LLM proxy key, the 12 `ENSEMBLE_AUTH_*` names, `ENSEMBLE_SELF_ENV`, everything — into
  its own `os.environ`, after `env -i`. Any allow-listed name the wrapper treated as empty
  (`:232 if [ -n "${!name:-}" ]`) is re-loaded with its raw `.env` text too (that parser strips
  neither quotes nor an `export ` prefix).

**Why this is critical and not merely theoretical:** `/proc/<pid>/environ` shows the exec-time block
only. In the flat layout it would list exactly the allow-listed names and look clean while the key
sits in the process. The natural runtime check is a FALSE NEGATIVE, and no test covers the wrapper
(F-4). The header's claim at `:19-21` / `:94-95` ("the key never enters the child environment") is
true only by virtue of the layout.

**Fix (wrapper, ~6 lines, fail-closed):** after `BIN` resolves, refuse when a `.env` exists in the
binary's PHYSICAL directory, naming the cause:

```bash
_bin_dir="$(cd "$(dirname "$BIN")" 2>/dev/null && pwd -P)" || exit 78
if [ -e "$_bin_dir/.env" ]; then
    _log "FATAL: $_bin_dir/.env exists beside the binary — run_app.py:17-31 would load it past the allow-list; refusing (exit 78)"
    exit 78
fi
```

Alternative: drop flat-layout support in this wrapper. Either way add a test node (F-4) and correct
the header claim to state the condition.

---

## NON-BLOCKING

### F-2 🟡 The pending ExecStart fix is NOT a one-line change (addendum to the KNOWN-PENDING item — not counted as a new finding)

Current line confirmed at `scripts/systemd/ensemble-views.service:23`:

```ini
ExecStart=/home/nea/agents-ensemble/ensemble-views
```

KNOWN-PENDING per the brief. But the wrapper locates everything from its OWN path, and it documents
install-root placement in three places (`:41-44`, `:128-131`, `:152-153`):

```bash
:144 _self="$(_resolve_symlink "${BASH_SOURCE[0]}")"
:157 _launcher="${ENSEMBLE_INSTALL_DIR:-$_self_dir}/launcher.sh"
:158 if [ ! -r "$_launcher" ]; then  ... exit 78
:179 INSTALL_DIR="$(resolve_install_dir "${BASH_SOURCE[0]}")" || exit 78
```

`resolve_install_dir` is a plain `pwd -P` of the script's directory unless `ENSEMBLE_INSTALL_DIR` is
set (`launcher.sh:179-191`). So with ExecStart moved to `<INSTALL_DIR>/scripts/systemd/ensemble-views`
and nothing else changed: `:157` looks for `<INSTALL_DIR>/scripts/systemd/launcher.sh` → not readable
→ **exit 78 before anything else**, and `RestartPreventExitStatus=78` means the unit never starts.
Even with `:157` patched, `:179` would resolve `INSTALL_DIR` to `.../scripts/systemd`.

**The fix must carry:** `Environment=ENSEMBLE_INSTALL_DIR=/home/nea/agents-ensemble` in the unit (a
non-secret operational marker → the "five lines" comment at `:37-39` and the wrapper's `:49-50`
become six), or a wrapper that finds the launcher from the install root regardless of its own
subdirectory; the three stale docstring sites; and a test.

### F-3 🟡 No sandboxing at all on the Internet-facing unit; it runs as the same uid as the main

The whole `[Service]` block (`ensemble-views.service:16-55`) carries none of: `NoNewPrivileges`,
`ProtectSystem`, `ProtectHome`, `PrivateTmp`, `PrivateDevices`, `ProtectKernel*`,
`ProtectControlGroups`, `RestrictAddressFamilies`, `RestrictNamespaces`, `LockPersonality`,
`CapabilityBoundingSet`, `SystemCallArchitectures`, `UMask`. `User=nea` (`:18`) is the uid of the main
daemon — whose own environment holds the LLM proxy key, readable at `/proc/<main pid>/environ` by any
same-uid process. The wrapper's zero-env argument (`ensemble-views:19-21`) applies in reverse: an RCE
in the public surface reaches the main's secrets laterally.

What is right: no `EnvironmentFile=` (`:22`), exactly five non-secret `Environment=` lines (`:40-46`),
a specific LAN bind rather than `0.0.0.0` (`:42`), port 9850 > 1024 (no capability needed), and nothing
that stops the start given a readable ExecStart path.

**Fix — add, and boot-verify each (a wrong directive fails at START, 203/EXEC or a namespace-setup
error):** `NoNewPrivileges=yes`, `ProtectSystem=full` (or `strict` + explicit `ReadWritePaths=`),
`ProtectHome=read-only`, `PrivateTmp=yes`, `PrivateDevices=yes`, `ProtectKernelTunables=yes`,
`ProtectKernelModules=yes`, `ProtectKernelLogs=yes`, `ProtectControlGroups=yes`,
`RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `RestrictNamespaces=yes`, `RestrictRealtime=yes`,
`RestrictSUIDSGID=yes`, `LockPersonality=yes`, `SystemCallArchitectures=native`,
`CapabilityBoundingSet=`, `UMask=0077`, `MemorySwapMax=0`.

**Do NOT add blindly:** `ProtectHome=yes`/`tmpfs` (ExecStart and the install are under `/home` — this
WOULD stop the service from starting) and `MemoryDenyWriteExecute=yes` (a PyInstaller binary needs
W→X mappings). `SystemCallFilter=@system-service` only after a measured boot. A dedicated system user
would close the lateral path properly but needs install-dir read permissions — a phase B decision.

### F-4 🟡 The wrapper has ZERO test coverage — contracts (a) and (b) have no red-capable node

```
git grep -ln "ensemble-views\|ALLOWED_ENV_NAMES\|UNIT_OWNED_ENV_NAMES\|_allow_listed_env" -- tests test
→ tests/benchmarks/fixtures/output_compactor/grep/041_G8_s1_code_fixture_hits.txt.txt   (unrelated fixture)
```

`tests/unit/test_standalone_mode_fence.py` imports nothing from the wrapper. The 14-name list, the
`env -i` mechanism, the unit-owned restore, empty-is-absent, and the role guard are all unexercised.

**Fix — three nodes, no daemon, no real launcher:** point `ENSEMBLE_INSTALL_DIR` at a temp dir holding
a STUB `launcher.sh` that defines only `load_env_file(){ :; }`,
`resolve_install_dir(){ printf '%s\n' "$ENSEMBLE_INSTALL_DIR"; }` and
`resolve_binary(){ printf '/usr/bin/env\n'; }`; then
1. **static pin** — parse the `ALLOWED_ENV_NAMES=(...)` block (`:96-111`) and assert the exact set;
2. **canary** — run the wrapper with `LLM_CANARY=1` inherited and the role set; assert the names the
   child prints equal the allow-list and the canary is absent;
3. **role guard** — `''`, `Public-Surface`, `'public-surface '`, `' public-surface'`, `public-surfaceX`,
   `main-fenced` each exit 78 with the FATAL line.

### F-5 🟡 The dedicated "no widening" node is not red-capable for the prefix form on its own

`test_standalone_mode_fence.py:366-367` installs the fence on a BARE `FastAPI()` — no other route sits
under `/views/public`, so a prefix-form call would still tag exactly two and `:386 assert len(tagged) == 2`
stays GREEN. The prefix form IS caught today, but only indirectly: the decoy `@app.get("/views/public/board/index.html")`
at `:320` gets tagged under the prefix form (`daemon/auth/route_meta.py:90-92`) and the module's own
ASSERTION 2 raises at `:324`. Delete ASSERTION 2 while switching to the prefix form and nothing goes red.

**Fix:** in the `:353` test, add the same decoy BEFORE `install_fence(app)` and assert
`getattr(decoy_route, AUTH_PUBLIC_ATTR, False)` is falsy alongside `len(tagged) == 2`.

### F-6 🟡 (declared deferral → CONDITION on phase B) No red-capable node for `include_router` at the mount site

By the file's own words: `:14-15` ("B7 … PHASE B ADDS THEM TO THIS FILE; they are NOT here") and the
module docstring `live_views_fenced.py:68-71`. The backstop at `:224-231` cannot fire when the mount site
uses `include_router` — `install_fence` is simply never called, and the fence would land behind the live-views
include and the SPA catch-all (`:58-63`: "VOIDED — not degraded, VOIDED"). Nothing mounts the fence in
this commit, so this is not a defect in phase A — it is an unenforced contract.

**Condition — the phase B mount commit lands, in the SAME commit:** (i) a real-app route-table assertion
(`create_app()` under the fenced role: the two `live_views_public_fenced` routes are `app.router.routes[0]` and `[1]`);
(ii) a behavioural leg through the real app AND the real auth chain — anonymous GET and POST to
`/views/public/board/index.html`, `/docs`, `/openapi.json` → 410, never a redirect; (iii) a static pin that
`daemon/api.py` calls `install_fence(` and never hands the fence router to `include_router`.

### F-7 🟡 A role fallthrough under the public unit boots the MAIN path — the host-wide-sweep hazard

`daemon/__main__.py:834-857`:

```python
:834 _mode = resolve_standalone_mode(yaml_role=config.live_views.standalone_role)
:835 if _mode.source == "invalid":        # logs, resolves NEUTRAL
:844 if _mode.role == ROLE_PUBLIC_SURFACE:
:857     _serve_public_surface(config, _mode, run_preflight)
         return                           # ← otherwise: falls through to the MAIN boot
```

The entry check is exact on the resolver's output ✓. But if the SHARED install yaml's
`live_views.standalone_role` conflicts with or invalidates the env role, the process falls to the main
boot — inside the `ensemble-views` unit, with the wrapper's reduced env, under the main's lifespan.
That lifespan is where the RAM-guard boot sweep lives (`daemon/api.py:3236`, `:5730`), the unit carries
no `ENSEMBLE_RAM_GUARD=0` line (`ensemble-views.service:47-49`), and the name is not allow-listed — so
the wrapper cannot switch it off either. That is "a neutral/main-role default boot", the exact hazard the
front door relayed (host-wide, prefix-only sweep; anomaly d0b04933).

Verified by grep: the slim path does NOT reach a sweep — `standalone_public_lifespan.py:23-25` mentions
it in a docstring only, and the public role skips the stale-subprocess sweep at `__main__.py:794-803`.

**Fix (two lines of defence):** (1) in the dispatch, refuse instead of falling through —
`if _public_role and _mode.role != ROLE_PUBLIC_SURFACE:` log error + exit 78; (2) add
`Environment=ENSEMBLE_RAM_GUARD=0` to the unit and `ENSEMBLE_RAM_GUARD` to `ALLOWED_ENV_NAMES`,
mirroring the explicit pin the unit already carries for `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES` (`:44-46`).

---

## SUGGESTIONS

- **F-8 🟢 The unit-owned restore guards against `.env` only, not yaml.** `:220-227` restores the four
  markers after the `.env` load; the bind is then read from merged config (`__main__.py:697-698`). If
  yaml wins for `live_views.standalone_bind_*` — the env-vs-yaml measurement already scheduled in the
  follow-up — the shared install yaml can override the unit's bind. If so, pin the bind from the env tier
  in the dispatch, as the role already is.
- **F-9 🟢 Role matching is exact in the wrapper, tolerant in the daemon.** `ensemble-views:269` is byte
  exact; `__main__.py:792` uses `.strip().lower()`. The direction is fail-safe (a mis-cased role skips a
  cleanup sweep and takes the neutral path), but make the daemon's pre-check exact so both gates agree.
- **F-10a 🟢 Enablement.** `PartOf=ensemble-main.service` (`:14`) propagates the promote's STOP; the
  "brings BOTH units" restart (`:58-60`) depends on the `[Install] WantedBy` symlink, which exists only
  after `systemctl enable ensemble-views`. Without it every promote leaves the surface DOWN. Runbook check.
- **F-10b 🟢 `MemorySwapMax` is unset** — `MemoryMax=1600M` caps RAM, not swap. Set `MemorySwapMax=0`.
- **F-10c 🟢 Client IP behind the edge.** `uvicorn.Config` at `__main__.py:707` sets neither
  `proxy_headers` nor `forwarded_allow_ips`. The per-IP passcode bucket/lockout keys on whichever client
  IP uvicorn derives — a shared-bucket lockout DoS if the proxy is untrusted, a spoofable XFF if it is
  trusted too broadly. Tester to measure.
- **F-10d 🟢 Fence log line.** `live_views_fenced.py:134-140` logs one WARN per refused request with the
  percent-decoded path — unauthenticated log volume on the public namespace (journald's per-service rate
  limit bounds it) and control characters in the journal line. Ratified by the plan ("a WARN log, EVERY
  method"), so not a defect; consider `%r` for the path.
- **F-10e 🟢 Nits.** `executor_family.sh:180` calls the wrapper "an executable .sh" (it is extensionless).
  The bounded reap polls `kill -0` (`ensemble-views:305`), which also succeeds on an unreaped zombie —
  measure `systemctl stop` latency.

---

## CONTRACT CONFORMANCE

| Clause | Result | Evidence |
|---|---|---|
| (a) wrapper fail-closed | **✗ in the flat layout** (F-1); mechanism otherwise ✓ | `env -i` from `CHILD_ENV` `:343`; subshell `.env` load `:202-237`; empty-is-absent `:232`; unit-owned restore `:220-227` |
| (a) 14 names, none extraneous | ✓ | `:96-111` — exactly the 14 in the brief's order; no provider name present |
| (b) role guard exact, exit 78 | ✓ | `:266 _role="${_e#*=}"` (first `=`); `:269 [ "$_role" != "public-surface" ]` — quoted `test`, case-sensitive, no pattern; `:271 exit 78`; evaluated on `CHILD_ENV`, before any binary runs (`:279`) |
| (c) unit | ExecStart KNOWN-PENDING (`:23`); starts otherwise; hardening gaps F-3, F-2 | `:17-19`, `:24-31`, `:52-54` |
| (d) front-insert at 0/1 | ✓ | `:213-214 for offset, route in enumerate(routes): existing.insert(offset, route)` |
| (d) backstop: not first | ✓ | `:219-231` identity check on `table[:len(routes)]` → `RuntimeError` |
| (d) backstop: tag set not widened | ✓ (delta form) | `:234-255` — ids tagged before vs after; correct on the real main where 11 routes are already public |
| (d) CLASS endpoint | ✓ | `:120-129 async def __call__(self, scope, receive, send)`; `:166-168 Route(path, endpoint, methods=None, …)` |
| (d) exact-path tag, never prefix | ✓ | `:239-240 tag_routes_by_path(app, exact_path=shape)`; `route_meta.py:88-89` is template equality, `:90-92` is the prefix form |
| (e) five tool edits | ✓ all minimal, additive, no authority widened | table below |

On the unit's restart policy, which is correct and worth stating: `Restart=on-failure` + `RestartSec=10`
+ `RestartPreventExitStatus=75 78` (`:24-29`) matches the wrapper's exit map exactly (`:380-386`);
`SuccessExitStatus=143` matches the forwarded-TERM path (`:361`); `KillMode=mixed` matches a
non-`exec` wrapper that forwards signals (`:292-299`); `TimeoutStopSec=90` exceeds `CHILD_STOP_WAIT_S=70`.
The default start limit (5 in 10s) cannot trip at `RestartSec=10`. The 75 ladder is bounded at 6 attempts.

### (e) The five tool edits

| File | What the diff does | Judgement |
|---|---|---|
| `daemon/tools/_systemctl_guard.py` | Three additive name-table entries: `"ensemble-views"` in `LIVE_NAME_PATTERNS` (`:207`), `("9850", r"\b9850\b")` in `MEANINGFUL_PATH_PATTERNS` (`:216`), `ensemble-views` in `_ENSEMBLE_TOKEN_RE` (`:681`). | Minimal ✓ correct ✓. The guard now RECOGNISES the new unit and port as live-install subjects — stricter, not wider. Complete: `ensemble-demo` / `ensemble-main` are enumerated at exactly those sites in the file (grep). |
| `daemon/tools/board_link.py` | Replaces a guessed error string with the cause-named envelope via two helpers imported from `.live_views` (`:59-62`, call at `:245-246`). | Minimal ✓. `service` is bound and non-None by `:227` / `:233`. Message-only; the `subsystem_disabled` branch is unreachable here (already handled `:233-236`) — harmless. |
| `daemon/tools/live_views.py` | Adds `_passcode_absence_reason` / `_passcode_absence_envelope` (`:91-185`) and swaps view_link's message (`:412-421`). | Minimal for A14, not a leftover. Authority unchanged, but it adds an agent-triggerable `ViewPasscodeCipher()` construction on the absence path (docstring `view_passcode_service.py:195-217`: Fernet + HMAC derivation, raises `ViewPasscodeCipherUnavailable`; body not read). The envelope is an agent-readable oracle on key presence/validity — acceptable given the project's `ens_env_read` posture. |
| `daemon/tools/upgrade_journal.py` | Appends the two artifact paths to `EXECUTOR_FAMILY_PATHS` (`:6031-6032`). | Minimal ✓ additive; they become subject to the family's stamp checks. |
| `scripts/upgrade/executor_family.sh` | Appends both paths to the member list (`:115-116`) and the wrapper ALONE to the exec-bit list (`:190`), with the reasoning. | Minimal ✓ consistent with the Python tuple. Open: the install DESTINATION `executor_family_install` writes to was not read — the follow-up's ExecStart path must equal it (F-2). |

---

## TEST JUDGEMENT — can the fence's tests FAIL a wrong implementation?

| Wrong implementation | Node that goes RED | Result |
|---|---|---|
| Fence mounted with `include_router` instead of `install_fence` | **NONE in this commit** — `:14-22` defers the mount-level assertions to phase B (B7) | ✗ **F-6** — condition on phase B |
| Fence placed after another route | `test_standalone_mode_fence.py:311` — `install_fence(app)` at `:324` raises (`live_views_fenced.py:224-231`); without the backstop, the order assert at `:334-336` (competitor route at `:320`) | ✓ RED |
| Function endpoint instead of a class | `:270` — `:283 assert route.methods is None`, `:288` isinstance; independently behavioural `:236→:244` and `:250→:258` (405 ≠ 410) | ✓ RED, two independent nodes |
| Prefix form of the public tag | **Indirect only** — `:311/:324` via the decoy at `:320` + ASSERTION 2. The dedicated node `:353` stays GREEN on its bare app (`:366-367`, `:386`) | ⚠ **F-5** |
| Unlisted variable passing through the wrapper | **NONE** — no tracked test mentions the wrapper | ✗ **F-4** |
| *(b) role guard not exact* | **NONE** | ✗ **F-4** |

What the tests DO prove, well: the 410 envelope by parsed keys, key set, and raw bytes (`:147-164`);
its own headers and `no-store` (`:167-179`); no page-shaped CSP (`:182-197`); exactly one WARN per
refusal (`:200-233`); every one of seven methods on both declared shapes plus the trailing slash
(`:236-267`); the class endpoint (`:270-291`); both declared shapes and not the private catch-all's
(`:294-308`); front-of-table order and idempotency (`:311-345`); public-tagged and un-widened on a
bare app (`:353-389`).

---

## UNVERIFIED

Nothing was executed. For the tester — set **`ENSEMBLE_RAM_GUARD=0`** and
**`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`** on ANY daemon booted, and do not boot one while other
lanes are executing (front-door interim rule):

- **U-1 Boot.** `systemd-analyze verify` on the unit; boot under the wrapper; health by literal; the
  410 envelope by literal for GET and POST on `/views/public`, `/views/public/`,
  `/views/public/board/index.html`.
- **U-2 Child env.** Names in `/proc/<pid>/environ` ⊆ allow-list — **knowing this check is blind to
  post-exec `os.environ` additions (F-1)**; the slim app boots with NO provider/LLM variable (the
  allow-list drops all of them); the intended auth posture with the 12 `ENSEMBLE_AUTH_*` names dropped;
  `LD_LIBRARY_PATH` not required by the frozen binary (`env -i` drops it); stop latency and exit 143;
  `systemctl is-enabled ensemble-views` (F-10a).
- **U-3 F-1 precondition on live.** `ls -la` the PHYSICAL directory of the resolved binary
  (`readlink -f <INSTALL_DIR>/current/ensemble-prod`) and assert no `.env` there.
- **U-4** `resolve_standalone_mode` semantics (env-vs-yaml conflict, `invalid`, case) —
  `daemon/services/standalone_mode.py` not read (outside the brief's file set).
- **U-5** `load_env_file` (PATH refused, export, no eval) and the launcher's source guard
  (`launcher.sh:6175-6177` per the wrapper's header) — claimed, not read. Sourcing the install's
  launcher.sh runs its top-level statements under the wrapper's `set -u` (`:53`); behaviour with a
  launcher other than the reviewed one is unverified.
- **U-6** The RAM guard's default when `ENSEMBLE_RAM_GUARD` is unset (`daemon/config.py` not read; the
  implementer's note says absent can mean ON).
- **U-7** The module's census claim that no main route declares either exact fence path
  (`live_views_fenced.py:192-193`) — relied on, not re-measured.
- **U-8** `executor_family_install`'s destination; `ViewPasscodeCipher.__init__` body.
- **U-9** The Starlette/FastAPI internals (the `methods=None` rewrite; `include_router` appending) —
  taken from the module docstring's stated measurement (starlette 0.52.1 / fastapi 0.133.1) and from the
  tests that exercise them. **I ran no test**; "113 green" is the developer's claim.
- **U-10** env-vs-yaml precedence for `live_views.standalone_bind_*` (F-8).

---

## NOT REACHED

Nothing in the named file list: all 387 lines of the wrapper, all 60 of the unit, all 266 of the fence
module, all 432 of `test_standalone_mode_fence.py`, and the full `df76754df..8d65ef985` diffs of the six
edited files were read. Read outside the list only where a named file forced it: `run_app.py` (71 lines,
all), `launcher.sh:160-196` and `:5853-5873`, `route_meta.py:66-114`, the `ViewPasscodeCipher` docstring,
`board_link.py:216-251`, and three greps. NOT read, by instruction: the plan set, `standalone_mode.py`,
`standalone_public_app.py`, `standalone_public_lifespan.py` (grep only), `test_standalone_public_role.py`
and `test_standalone_mode_mint_base.py` (grep only), `config.py`.

## Recommended order for the follow-up code commit

F-1 and F-2 together (both are wrapper edits that need a boot to prove) → F-4's three wrapper nodes →
F-7's two lines → F-5's decoy → F-3's directive set, boot-verified one at a time.
