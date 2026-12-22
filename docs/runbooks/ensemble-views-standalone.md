# Ensemble-Views Standalone — Deployment Record (`ensemble-views.service`, `view.ensem.dev`)

**What this is.** The executed-deployment record for the standalone public listener
(`ensemble-views.service`, bound to `192.168.1.151:9850`, published at
`https://view.ensem.dev`). It records what was actually done on 2026-12-18/19, with the
DevOps receipts as evidence. It is NOT the design-time procedure — that is
`docs/runbooks/live-views-standalone.md` (the install/enable/flip/disable/rollback runbook
for the standalone role). Where the two differ, **this record governs**; the two known
divergences are: (1) the public base URL is **UNIT-OWNED** via the unit drop-in here, not
set through the shared base-URL flip of the design-time runbook's §4; and (2) the main
daemon is **untouched** throughout (no role drop-in, no restart, no base-URL change).

**Commission:** ENSEMBLE-53 — *the public live-views surface moves off the main daemon's
port into its own process*, so the main (`www.ensem.dev`) can become private-access only.
**(Post-flip state — ENSEMBLE-53 step 4, landed 2026-12-20):** the mint base is
`view.ensem.dev` (the shipped `config.yaml` `external_base_url`; the satellite already
resolves it from its UNIT-OWNED env), and `www.ensem.dev` is the private main — the
AUTHENTICATED lane's origin (the new optional `live_views.authenticated_base_url`).
Board item: `wi-d4cd7ddc`. Design plan of record:
`.agents/shared/planning/live-views-standalone-public-surface/`.

**Base.** `origin/latest` = `e8ad743af865df5674327af74207d198bc1d7b62` (= tag `v0.32.90`).
Release in place during the work: `current -> releases/v0.32.90`, main `ensemble-main.service`
active, `NRestarts=0` since the v0.32.90 boot `2026-12-18T22:31:34Z`. Nothing below
changes the main.

**Evidence set (read-only; never edited).** DevOps receipts under
`/home/nea/Code/data-center-scripts/.agents/shared/planning/view-ensem-dev-public-lane/`:
`PREP-REPORT.md`, `APPLY-plan-and-probes.md` (incl. both STATUS blocks — the first
`## STATUS — 2026-12-18T22:42Z (DevOps, PHASE APPLY under the Emperor's go)` and the final
`## STATUS — 2026-12-18T23:1xZ (DevOps): PHASE APPLY COMPLETE`; the file was last updated
`23:10:33Z`), `OPERATOR-HANDOVER.md`,
`wrapper-allowlist.diff`, `ensemble-views.override.conf`. Edge objects (reference only, never
duplicated here): repo `disillusioners/data-center-scripts`, branch
`feature/view-ensem-dev-public-lane` (tip `99c4406ca21471edc77deaa112de3cfd3288b5ed`),
edge objects at tree `6cfddf66f29cd297e0d1c195a8299d41aff144b9`.

**Provenance of the post-start facts.** Everything after the refused agent start (environ on
both processes, ufw, edge, probes) is VERIFIED, on three tiers:
1. the on-disk `## STATUS — 2026-12-18T23:1xZ (DevOps): PHASE APPLY COMPLETE` block —
   environ on both processes (MainPID 941778 / child 941853), ufw rules 7–11, the edge
   objects, `main_reachable`, probe hygiene, "all green";
2. board note #3147 (`wi-d4cd7ddc`, 2026-12-18T23:20:59Z, "view.ensem.dev IS LIVE — PHASE
   APPLY COMPLETE", devops `2b35b573`) — the probe table (gate 200, passcode POST 303 +
   `view_grant` cookie, page renders, 404 ×6, 301, `www` unchanged, write path with
   `creator_signal: "queued"`, baked token / no origin binding), the wants-link, the edge
   `Accepted/ResolvedRefs`, the `reports/` path note;
3. FRONT-DOOR RELAY ONLY — the four items §(f) lists: the 1833 B gate size, the cookie
   attribute string, the `X-View-Write-Token` / `credentials: omit` pair, and the 17-name
   measured child environ. Board note #3139 is cited only where it is the actual source —
   the APPLY GO note (see §(f)).

**Evidence discipline.** Every command and claim below traces to a receipt or a file in the
tree. Items that are not evidenced are marked `UNVERIFIED` / `NOT EXECUTED`. No secrets,
no passcodes, no LAN addresses beyond the set the receipts already carry
(`192.168.1.101`–`192.168.1.105`, `192.168.1.151`, `10.44.0.1`,
`104.21.27.81` / `172.67.141.214`).

---

## Satellite model addendum (2026-12-19) — supersedes the static-unit lifecycle below

The deployment record below (the executed `ensemble-views.service` install of 2026-12-18/19)
remains the historical record. The target model from the SATELLITES build replaces the static
system unit with a **kingdom-node start-time ensure**; the operator procedure is
`docs/runbooks/satellites-cutover.md`. The cutover date is the Emperor's decision and is
**NOT scheduled** — this addendum records the model only.

- **Unit:** a **USER-bus transient unit** `ensemble-satellite-views@<self-env>.service`
  (`systemd-run --user`), started from code at every kingdom-node start. `--collect`;
  `Restart=no`; **NO `User=` / `--uid` / `--gid`** — on the user bus they break the unit
  (`216/GROUP`); the unit runs as the caller. The daemon env lacks the bus variables, so the
  call sets `XDG_RUNTIME_DIR=/run/user/<uid>` and
  `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus` explicitly.
- **Port map (E11):** live **9850** · demo **9851** · dev **9852**. **v1 arms LIVE only**
  (`armed_deployments == ("live",)`) — the demo/dev rows are refusal-table data only; a
  non-live kingdom-node can never start or kill on 9851/9852.
- **Versioning (E13, Emperor ruling 2026-12-19):** at kingdom-node start the ensure probes
  `/views/livez`: not living ⇒ the approved kill-by-port + start path; living on a DIFFERENT
  release ⇒ graceful shutdown, start, bounded health wait, verify the NEW release answers;
  living on the SAME release ⇒ leave alone (same pid). The release is learned **locally**
  (`readlink /proc/<pid>/exe` → `releases/<ver>/…`, corroborated by start time), never over
  HTTP (`/views/livez` carries no version); unestablishable ⇒ refuse + report, kill nothing.
  Any mismatch is replaced, including the rollback shape.
- **Sandbox disclosure:** user transient units skip the mount-namespace sandbox. Of the 24
  designed directives, **4 are dropped at the call** (exec-refused 218/CAPABILITIES) —
  `PrivateDevices`, `ProtectKernelModules`, `ProtectKernelLogs`, `CapabilityBoundingSet` —
  and **6 are passed but NOT enforced** — `ProtectSystem`, `ProtectHome`, `PrivateTmp`,
  `ProtectKernelTunables`, `ProtectControlGroups`, `ReadWritePaths`. Both sets are disclosed
  in the `satellite_audit_events` audit row.
- **Audit:** `satellite_audit_events`; a `kill-pending` row is committed before any signal
  (a failed audit write ⇒ no signal and no start).

---

## (a) Preconditions

All must hold before §(b). STOP and report if any fails.

- Release in place: `readlink -f /home/nea/agents-ensemble/current` →
  `…/releases/v0.32.90`; `systemctl is-active ensemble-main` = `active`. MAIN is never
  touched by this procedure.
- The wrapper allow-list fix must be in the **running** payload, otherwise the D1b
  passcode POST answers 403. Concretely: the running wrapper
  (`/home/nea/agents-ensemble/scripts/systemd/ensemble-views`, sha256
  `38ad93e7…`) must carry `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` in both
  `ALLOWED_ENV_NAMES` and `UNIT_OWNED_ENV_NAMES`. It does — the installed copy is byte-identical
  to the v0.32.90 payload copy, which ships the allow-list change (the prepared
  `wrapper-allowlist.diff` is already in the payload; the diff's effectivity caveat is
  cleared).
- kubectl context `default` (= mtri). `~/bin/kubectl config current-context` printed
  before any apply.
- The five Envoy node IPs: `192.168.1.101`–`192.168.1.105`
  (mtri RKE2: master1–3 = `.101`–`.103`, node4–5 = `.104`–`.105`). Identical to the
  ufw `9797/tcp` set.
- DNS / baseline (measured): LAN resolver `127.0.0.53` maps `view.ensem.dev` AND
  `www.ensem.dev` → `10.44.0.1` (the Envoy Gateway; LAN probes bypass Cloudflare).
  Public: `view.ensem.dev` → `104.21.27.81` / `172.67.141.214` (Cloudflare-proxied).
  `www.ensem.dev` has **no** public A record. Pre-apply baseline on `view.ensem.dev`:
  **404 on every path**; TLS terminates with `CN=*.ensem.dev` (Let's Encrypt, expires
  2027-02-25). `www` soak baseline: `/views/public/board/index.html` 200,
  `/views/public/assets/mermaid/mermaid.min.js` 200, `/views/public/` 404,
  `/views/livez` 200 JSON (main lane).
  **UPDATE (measured 2026-12-20, HEAD-only — the post-flip scope):** on `view.ensem.dev`
  ONLY `PathPrefix /views/public` forwards (→ `ensemble-views:9850`); the direct lane
  `/views/<root>/<path>`, `/views/livez` and `/api/*` are **404** there. On `www.ensem.dev`
  the direct lane is ALIVE (`/views/board/index.html` → **302 →
  `/api/auth/login?return_to=…`**, behind the daemon's own auth), but
  `/views/public/qa-app/entry.js` is **404 `application/json`** on `www` (the main 9797
  serving it) while the same path is `200 application/javascript` on `view.ensem.dev` ⇒ the
  Angular SHELL Q&A views render ONLY on `view.ensem.dev`; template-rendered pages
  self-contain their assets and load on both hosts. (The repo manifest's `www`
  `/views/public` → 9850 rule is NOT what is live — see the §(i) note.)

---

## (b) Install the wrapper to the install root

The unit's `ExecStart` points at the **install-root** copy, not at `current/` (the release
pointer moves on every promote and would orphan the wrapper). The wrapper's own directory is
`scripts/systemd/`, so the unit also states `Environment=ENSEMBLE_INSTALL_DIR=/home/nea/agents-ensemble`.

```bash
install -d -m 0755 /home/nea/agents-ensemble/scripts/systemd
install -m 0755 /home/nea/agents-ensemble/current/scripts/systemd/ensemble-views \
                /home/nea/agents-ensemble/scripts/systemd/ensemble-views
sha256sum /home/nea/agents-ensemble/current/scripts/systemd/ensemble-views \
          /home/nea/agents-ensemble/scripts/systemd/ensemble-views        # must match
```

**VERSION-COHERENCE RULE (named follow-up, NOT implemented here).** The install-root copy is
a COPY of a payload file (`releases/<v>/scripts/systemd/ensemble-views`). Every promote that
changes the wrapper must refresh the install-root copy from the new payload, or it silently
goes stale. Today **no promote/adopt step does this**:
`scripts/upgrade/adopt-unit.sh` has **no `ensemble-views` arm** (grep count 0; PREP-REPORT §2;
the unit file's header cites §7.5 "second template resolver" as unimplemented). This is
recorded as named follow-up (Named follow-ups) and is deliberately not implemented by this doc.

**Receipt.** `/home/nea/agents-ensemble/scripts/systemd/ensemble-views` mode 755, owner
`nea:nea`, sha256 `38ad93e7f879663ce361204530ba473890a16e11a1fdd8e4c0dcedb0171f29ab`
== payload `releases/v0.32.90/scripts/systemd/ensemble-views`; payload untouched. Prepared diff
`wrapper-allowlist.diff` adds `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` to `ALLOWED_ENV_NAMES`
and `UNIT_OWNED_ENV_NAMES` (plus rationale comments); `bash -n` OK; patched sha256
`fdddffa9d0815197d78c90a8126e279ccc02d2869fd4b8e8f1187678ba48e6e5`. Semantics vs the diff:
identical beyond comments and array-entry ORDER (v0.32.90 appends the name last in both
arrays; both arrays are only iterated).

---

## (c) Install the unit and the drop-in

```bash
install -m 0644 /home/nea/agents-ensemble/current/scripts/systemd/ensemble-views.service \
                 /etc/systemd/system/ensemble-views.service
install -d -m 0755 /etc/systemd/system/ensemble-views.service.d
install -m 0644 <receipts dir>/ensemble-views.override.conf \
                /etc/systemd/system/ensemble-views.service.d/override.conf
```

**Unit** `/etc/systemd/system/ensemble-views.service`: 644, root, sha256
`91bc76698b2d24328f396596f9b423c625aa51e46ed8de5700ecbc04d8ada6ae` (== payload;
identical to the reviewed template).

**Drop-in** `/etc/systemd/system/ensemble-views.service.d/override.conf`: 644, root, with both
`Environment=` lines. Note: the quoted file's header says "NOT APPLIED" — that is the
PREPARED artifact's preparation-time state; the 23:1xZ STATUS block records it INSTALLED
(644 root:root). Quoted verbatim from `ensemble-views.override.conf`:

```ini
# /etc/systemd/system/ensemble-views.service.d/override.conf
# PREPARED 2026-12-18 (DevOps — INFRA COMMISSION view.ensem.dev, board wi-d4cd7ddc).
# NOT APPLIED. Scope: ensemble-views.service ONLY (the standalone public live-views
# unit). ensemble-main.service is untouched by this file.
#
# Zero-env contract (unit template): every Environment= line is a NON-SECRET
# operational marker (systemd exposes Environment= to any local uid via D-Bus).
# Secrets still reach the child ONLY through the wrapper's per-variable
# allow-list from <INSTALL_DIR>/.env. Nothing secret is added here.
#
# EFFECTIVITY:
#   FORWARDED_ALLOW_IPS                   — effective immediately (already allow-listed).
#   ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL — INERT until the wrapper's allow-list carries
#   the name (code change: wrapper-allowlist.diff — repo file scripts/systemd/ensemble-views).
#   Until then `env -i` drops it and the D1b passcode POST answers 403.
[Service]
# D1b — the public base URL the sidecar stamps into gate/redirect URLs.
# Unit-owned: the shared .env is the MAIN's lane (www.ensem.dev during the
# soak) and must never carry the view.ensem.dev value.
Environment=ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=https://view.ensem.dev

# uvicorn trusted-proxy list = the five Envoy nodes (mtri master1-3 + node4-5 =
# 192.168.1.101-105; the same set the ufw 9797 rules name). NEVER '*'.
# The live .env carries NO FORWARDED_ALLOW_IPS (measured 2026-12-18), so this
# inherited value is the one the wrapper emits to the child.
Environment=FORWARDED_ALLOW_IPS=192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104,192.168.1.105

# DELIBERATELY ABSENT: ENSEMBLE_DATA_DIR / DATA_DIR (E6-d). The data dir resolves to
# <INSTALL_DIR>/data via WorkingDirectory= (ReadWritePaths= names it); the wrapper
# forwards neither name, so a line here would be silently dropped — and a .env line
# without forwarding it would be the E6-(d) trap.
```

**Post-flip annotation (2026-12-20, ENSEMBLE-53 step 4).** The quoted drop-in text above is
the 2026-12-18 artifact and stays verbatim. Its "(www.ensem.dev during the soak)"
parenthetical describes the SOAK-TIME state: since the step-4 flip the shipped
`config.yaml` carries `external_base_url: https://view.ensem.dev` — the satellite's
UNIT-OWNED env and the shared yaml now AGREE, so the boot's `external_base_url DISAGREEMENT`
WARN (measured 2026-12-20 20:23:05Z while the install yaml still said `www`: `… the ENV tier
says https://view.ensem.dev … the install yaml says https://www.ensem.dev … ENV WINS`)
disappears after the install edit — and `www.ensem.dev` is the main's AUTHENTICATED lane
origin (the new optional `live_views.authenticated_base_url`). The rule itself — the public
base URL is UNIT-OWNED on this unit, never a `.env` line — is unchanged.

**Three rules this drop-in encodes (each is a trap, not a style choice):**

1. **`ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` is UNIT-OWNED, never the shared `.env`.** The main
   daemon reads the same `.env`; a `.env` line would flip BOTH processes at once. The shared
   `.env` is the main's lane (`www.ensem.dev` during the soak; since the 2026-12-20 step-4
   flip the main resolves `view.ensem.dev` from its yaml tier and carries `www.ensem.dev`
   as the AUTHENTICATED base).
2. **`FORWARDED_ALLOW_IPS` = the five Envoy nodes; never `*`.** The live `.env` carries no
   `FORWARDED_ALLOW_IPS`, so this inherited value is the one the wrapper emits to the child.
3. **`ENSEMBLE_DATA_DIR` / `DATA_DIR` are deliberately ABSENT.** The wrapper forwards neither
   name, so a line here would be silently dropped (E6-d — "never `ENSEMBLE_DATA_DIR` without
   forwarding"). The data dir resolves to `<INSTALL_DIR>/data` via `WorkingDirectory=`.

Then:

```bash
systemctl daemon-reload
# Recommended pre-start check (NOT executed in this lane — no receipt carries it;
# the executed sequence recorded only daemon-reload → LoadState/FragmentPath/DropInPaths):
#   systemd-analyze verify /etc/systemd/system/ensemble-views.service
```

**Receipt.** `daemon-reload` done: `LoadState=loaded`, `FragmentPath` + `DropInPaths` set,
`UnitFileState=disabled` at that point (not enabled, per fence). Effective Environment carries
both drop-in lines.

---

## (d) Start + enable — an OPERATOR ACT

The daemon's rogue-containment overlay **refuses agent-issued `systemctl` verbs on
`ensemble-*` units**: DevOps's `systemctl start` was REFUSED (sudo and non-sudo, and the
bundled command) — not bypassed. The unit stayed inactive and nothing listened on
`:9850` until the operator acted. This is the documented, intended boundary, not a defect.

**Executed form (OPERATOR-HANDOVER §2):**

```bash
sudo systemctl enable --now ensemble-views.service
```

Operator start at `2026-12-18T22:56:21Z`: active + enabled; wants-link
`/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service ->
/etc/systemd/system/ensemble-views.service` created.

**Why `enable` and not only `start` (superseding the earlier "start, NOT enable" plan).**
The unit declares `WantedBy=ensemble-main.service`, so enabling adds the wants-link that makes
main's boot pull the sidecar up after a reboot. `PartOf=ensemble-main.service` already
restarts it together with main on a promote. Both processes then always run on the same
release. (The earlier plan said "start, NOT enable" — a reboot gap; the handover superseded
it with `enable --now`.)

**Semantics to record:**
- `WantedBy=ensemble-main.service` ⇒ enabling creates the wants-link under MAIN's unit, so
  main's boot pulls the sidecar up after a reboot.
- `PartOf=ensemble-main.service` ⇒ the sidecar restarts with main on a promote ⇒ both
  processes stay on ONE release.
- No `Requires=`, no `BindsTo=` ⇒ the public surface is NOT killed by the main failing.

**Dated note (2026-12-19):** these `PartOf=`/`WantedBy=` semantics are superseded by the
satellite model (addendum above). With the ensure path, the promote's own restart of the main
triggers the satellite roll at the NEW main's start (E13); the unit carries no `PartOf=` toward
the main and is never enabled at boot. See `docs/runbooks/satellites-cutover.md`.

**Wants-link path (VERIFIED):** `/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service -> /etc/systemd/system/ensemble-views.service`.

---

## (e) ufw — five rules

```bash
for ip in 192.168.1.101 192.168.1.102 192.168.1.103 192.168.1.104 192.168.1.105; do
  ufw allow proto tcp from "$ip" to any port 9850 comment 'ensemble-views via envoy'
done
ufw status numbered | grep 9850     # expect exactly 5 lines
```

**Receipt.** Rules 7–11: `9850/tcp ALLOW IN 192.168.1.101–105 # ensemble-views via envoy`
(verified in `ufw status numbered` + live `ufw-user-input` chain). No wildcard rule.
ufw was already active with `Default: deny (incoming)`; the `9797` set and `22/tcp` were
untouched. No `9850/tcp` rule existed before this step.

---

## (f) Verification

```bash
systemctl is-active ensemble-views.service                       # active
ss -tln | grep ':9850'                                         # 192.168.1.151:9850 LISTEN
journalctl -u ensemble-views.service -n 50 --no-pager           # "starting the standalone public surface"; no exit 78
```

**Environ check on the SERVING CHILD (the decisive check).** The wrapper (MainPID) AND the
serving child both carry the two lines:

```bash
PID=$(systemctl show ensemble-views.service -p MainPID --value)
tr '\0' '\n' < /proc/$PID/environ | grep -E 'EXTERNAL_BASE_URL|FORWARDED_ALLOW_IPS'   # wrapper
tr '\0' '\n' < /proc/$(pgrep -P "$PID" | head -1)/environ \
  | grep -E 'EXTERNAL_BASE_URL|FORWARDED_ALLOW_IPS'                                   # child
```

Each must print exactly two lines:
`ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=https://view.ensem.dev` and
`FORWARDED_ALLOW_IPS=192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104,192.168.1.105`.
If either line is missing: the wrapper allow-list is not in the running copy (precondition
not met) — STOP before the edge and report.

**Receipt.** Wrapper (MainPID 941778) AND serving child (941853, `current/ensemble-prod`)
both carry `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=https://view.ensem.dev` +
`FORWARDED_ALLOW_IPS=192.168.1.101,…,.105`; the child additionally carries role
`public-surface` and bind `192.168.1.151:9850`; `LISTEN 192.168.1.151:9850`. The MEASURED
child environ carried **17 names** (FRONT-DOOR RELAY ONLY). Array size for reference: the wrapper's `ALLOWED_ENV_NAMES`
is **21 names at 2026-12-22** (PORT/HOST added) (counted at `origin/latest`) — the design-time runbook's
"18-name" figure is stale by the one D1b addition.

**Required check — the base URL is unit-owned.** The shared `.env` carries **NO**
`EXTERNAL_BASE_URL` (verified). That is what proves the value comes from the unit drop-in,
not from the `.env` the main daemon reads.

**Sidecar on the LAN (edge bypassed):**

```bash
curl -sS -o /dev/null -w '%{http_code}\n' http://192.168.1.151:9850/views/public/board/index.html   # 200
```

**Sidecar's own health:**

```bash
curl -sS -i http://192.168.1.151:9850/views/livez
```

Expected: `200`, body carrying `"status":"ok"`, `"role":"public-surface"`,
`"serving":true`, and **NO `roots` field**. (The edge's `PathPrefix /views/public` never
forwards `/views/livez` — it starts `/views/l`.)

**Public probes on `https://view.ensem.dev` (Vantage A = LAN resolver → `10.44.0.1` =
Envoy direct, `server:` header is NOT cloudflare; Vantage B = outside via Cloudflare
`104.21.27.81` / `172.67.141.214`, responses carry `cf-ray` / `server: cloudflare`):**

```bash
H=https://view.ensem.dev
# 1 template page renders (baseline 404 -> expect 200 text/html)
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' $H/views/public/board/index.html
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' $H/views/public/assets/mermaid/mermaid.min.js
# 2 passcode GATE (expect 200 text/html, form present)
KNOWN_PAGE=/views/public/reports/2026-12-16/qa-improvements-live-test.html
curl -sS -o /tmp/gate.html -w '%{http_code} %{content_type}\n' $H$KNOWN_PAGE; grep -ci passcode /tmp/gate.html
# 3 passcode POST — D1b. Passcode via env var expansion (or a mode-600 temp file,
#    `--data-urlencode code@file`), never inline; field name read from the gate form.
#    MEASURED success = 303 (+ the view_grant cookie).
#    403 => external_base_url is NOT reaching the sidecar (check the environ grep,
#    wrapper allow-list, drop-in).
curl -sS -c /tmp/cj -b /tmp/cj -o /dev/null -w '%{http_code}\n' -X POST \
  --data-urlencode "passcode=${PUBLIC_PASSCODE:?set via env}" $H$KNOWN_PAGE
# 4 enumeration oracle — must stay unreachable via the public name (expect 404 on view;
#    contrast: www -> 200 during the soak)
for p in /views/livez /livez /readyz /api/instances /openapi.json /docs; do
  printf '%-16s ' $p; curl -sS -o /dev/null -w '%{http_code}\n' $H$p
done
# 5 http -> https 301
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' http://view.ensem.dev/views/public/board/index.html
# 6 (optional) interactive Q&A state with a known view_id
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' $H/views/public/interactive/<view_id>/state
rm -f /tmp/gate.html /tmp/cj
```

**Pass criteria.** The two template pages (`/views/public/board/index.html`,
`/views/public/assets/mermaid/mermaid.min.js`) 200; gate 200 + form; POST ≠ 403; every oracle
path 404; 301 → https; `www` route unchanged; `ensemble-main` `NRestarts` unchanged.

**Attribution.** The on-disk `## STATUS — 2026-12-18T23:1xZ (DevOps): PHASE APPLY COMPLETE`
block carries the environ/ufw/edge rows (MainPID 941778 + child 941853), `main_reachable`,
probe hygiene and "all green". The probe TABLE (gate 200 · POST 303 + `view_grant` cookie ·
authed GET 200 ("page renders") · 404 ×6 · 301 · `www` unchanged · write path
`/state`→`/answer`→`/commit` 200 with `creator_signal: "queued"`) is from board note #3147
(`wi-d4cd7ddc`, 2026-12-18T23:20:59Z, "view.ensem.dev IS LIVE — PHASE APPLY COMPLETE",
devops `2b35b573`), which landed after the STATUS block. FRONT-DOOR RELAY ONLY (not in the
STATUS block, not in the note) — the tester confirmed these four are consistent with the code,
but they are NOT receipted and must not be presented as such: the **1833 B** gate size; the
cookie attribute string (`HttpOnly; Secure; SameSite=Lax; Max-Age=86400`); the header/credentials
pair (`X-View-Write-Token`, `credentials: omit`); and the **17-name** measured child environ.

**MEASURED probe results (board note #3147, LAN via `10.44.0.1` AND outside via Cloudflare):**

| Probe | Measured (note #3147 wording) |
|---|---|
| gate GET | **200** (form) |
| passcode POST | **303** + `view_grant` cookie |
| page renders after grant | **200** (authed GET; note wording: "page renders") |
| `/views/livez` `/livez` `/readyz` `/api/instances` `/openapi.json` `/docs` | **404 ×6** on the public name |
| http → https | **301** |
| `www` | unchanged — its `/views/livez` still **200** during the soak |

**Write path through the new origin (measured, note #3147):** `/state` 200 → `/answer` 200 →
`/commit` 200 (`creator_signal: "queued"`, answers unchanged). The view's baked token works on
the new origin — there is **NO origin binding** (note wording: "the baked token works (no origin
binding)"). The token is sent in the `X-View-Write-Token` header with `credentials: omit`
(RELAY-ONLY — see the four items above).

**Correct public path note.** The passcode-gated page's correct public path is
`/views/public/reports/2026-12-16/qa-improvements-live-test.html` (root `reports`). The path
without `reports/` is the daemon's uniform 404 `{"error":"view not found"}` — not an edge
fault. Board note #3139 (the APPLY GO note) is the cited source for this note; no value is carried here.

**Probe hygiene (receipt).** Passcode supplied via a mode-600 temp file consumed by
`curl --data-urlencode code@file` and shredded immediately (the tool's `env` parameter is
inert); grant-cookie jars and all scratch files shredded/removed. The write probe re-saved
one question's existing value (no data change) and committed the unchanged answer set
(`answer_set_hash` unchanged; dedup prevents a second creator signal for the same set).

**First-use note (sidecar-only, devops #3147).** During the soak the publish tool returns the
`www` URL (the main's base); on `www` the shell page serves but its `qa-app` assets 404
(sidecar-only root), so a shell view renders nothing there — open shell views on
`view.ensem.dev` only. Proposed follow-up: the shell page should name/redirect to its origin,
or the publish tool should return the sidecar URL for `renderer=shell`.

---

## (g) Rollback

Reversible, no MAIN involvement (APPLY §4).

```bash
K=~/bin/kubectl; T=6cfddf66f29cd297e0d1c195a8299d41aff144b9; REPO=/home/nea/Code/data-center-scripts
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml" | $K delete -f -   # view.ensem.dev -> 404 baseline
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/endpoint-views.yaml"        | $K delete -f -
# Roll back the unit (it is ENABLED — wants-link + PartOf= — so a bare `stop` leaves it able
# to come back on reboot / a main restart; disable first):
sudo systemctl disable --now ensemble-views.service
# ufw removal (optional; highest rule number first):
ufw status numbered | grep 9850   # then: ufw delete <n> ×5
# drop-in/unit may stay in place (inert while the unit is disabled) or be removed on request.
```

To take it back down without deleting the edge: `sudo systemctl disable --now ensemble-views.service`.

**What survives.** Everything. No migration delta, no schema change, no data loss — the
minted passcode rows live in the DB and both processes read them. What is lost is only the
second process's uptime. The promoted artifact itself is NOT rolled back (the standalone is
the SAME binary).

---

## (h) Troubleshooting

- **Passcode POST returns 403.** The base URL is not reaching the sidecar. Check: the environ
  grep on the CHILD (§(f)); the running wrapper must carry the allow-list (v0.32.90+ payload)
  — if it does not, the drop-in is inert and the `.env` wins for non-unit-owned names, which
  then drop the name via `env -i`. Fix the wrapper (refresh from a payload that carries the
  allow-list change) before re-applying the edge.
- **503 at the edge.** ufw rules missing or the unit down. Do NOT apply the edge while the
  sidecar is down — it would publish 503 instead of the 404 baseline. Bring the sidecar up
  first.
- **404 on every path.** The edge objects are not applied (the pre-apply baseline). Apply the
  backend first, then the route (§(i)).
- **`{"error":"view not found"}` JSON 404 on a page that should exist.** The path is missing
  `reports/` — the page lives at `/views/public/reports/<rel>`; this is the daemon's uniform
  response, NOT an edge fault.
- **`main_reachable:false` in `/views/livez`.** NOT load-bearing and not a fault. MEASURED:
  `probe_main()` (`daemon/standalone_public_app.py:387`) GETs
  `http://{daemon.host}:{daemon.port}/livez` (loopback when wildcard). The wrapper does not
  forward `PORT`/`HOST`, so `daemon.port` resolves to the config default `${PORT:-8088}`
  (`config.yaml:115`) and the sidecar probes `127.0.0.1:8088`, where nothing listens;
  MAIN's real `/livez` on `9797` answers 200. The field's only consumer is `resolve_health()`
  (`daemon/standalone_public_app.py:691`), where "main-unreachable" is a `200` state; no
  `/views/public/interactive/*` path reads it (whole-tree grep: only
  `daemon/standalone_public_app.py` + `app.state.public_health = gate.refresh(engine)` in
  `daemon/standalone_public_lifespan.py`). Both anchors confirmed at `origin/latest`.

- **Never put a live passcode in a board note.** The public board page
  (`/views/public/board/index.html`, on BOTH `www` and `view.ensem.dev`) renders every note
  body verbatim — a passcode in a note is published to every viewer of that page. Deliver
  passcodes in chat; the board is a public page.

---

## (i) Edge objects (reference only — do not duplicate their content)

Repo `disillusioners/data-center-scripts`, branch `feature/view-ensem-dev-public-lane`
(tip `99c4406ca21471edc77deaa112de3cfd3288b5ed`); edge objects at tree
`6cfddf66f29cd297e0d1c195a8299d41aff144b9` (an ancestor of the tip). Apply order:
backend FIRST, route SECOND; dry-run first.

```bash
K=~/bin/kubectl; T=6cfddf66f29cd297e0d1c195a8299d41aff144b9; REPO=/home/nea/Code/data-center-scripts
# byte-exact to the pushed commit (not the working tree)
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/endpoint-views.yaml"        | $K apply --dry-run=server -f -
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml" | $K apply --dry-run=server -f -
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/endpoint-views.yaml"        | $K diff -f -   # expect: create Service + Endpoints
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml" | $K diff -f -   # expect: create 2 HTTPRoutes
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/endpoint-views.yaml"        | $K apply -f -   # backend FIRST
git -C "$REPO" show "$T:infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml" | $K apply -f -   # route SECOND
```

**Objects.** `endpoint-views.yaml`: selectorless Service `ensemble-views` (ns `ensemble`,
`9850→9850`) + hand-written Endpoints `192.168.1.151:9850` — an exact mirror of
`endpoint.yaml` (live `ensemble-live`: clusterIP None, `9797→9797`, Endpoints
`192.168.1.151:9797`). `view-ensem-dev-httproute.yaml`: 2 HTTPRoutes in ns `ensemble`,
hostnames `["view.ensem.dev"]`, parentRefs `gateway/envoy-gateway` sectionName
`https-gateway-ensem-dev` (rule: `PathPrefix /views/public` → `ensemble-views:9850`,
timeout 30m) and `http-gateway-ensem-dev` (301 → https). Both listeners exist live on the
Gateway (`*.ensem.dev`, cert `ensem-dev-cert`).

**Invariants.** The feature-branch tip is `99c4406ca21471edc77deaa112de3cfd3288b5ed` (docs-only);
`6cfddf6` is the apply tree (an ancestor of the tip). Repo at `6cfddf6`: 50 HTTPRoute documents
(38 → envoy-gateway, 12 → cilium-gateway), 50/50 carry hostnames, 0 hostname-less. Live
cluster: 42 objects (34 envoy-gateway, 8 cilium-gateway), 0 hostname-less. The 3 sectionName-less
routes are `rancher|one|test.mtri.app` catch-alls — none can shadow `view.ensem.dev`; no
`*.ensem.dev` hostname route exists on the listener. `/views/livez` is registered with
`include_in_schema=False` (`daemon/api.py:8451`) — outside `/views/public`, so the PathPrefix
excludes it by construction.

**Fences.** Only the two NEW files present at tree `6cfddf6` (added in `e2715e7`) were applied (`endpoint-views.yaml`,
`view-ensem-dev-httproute.yaml`); `6cfddf6`'s `httproute.yaml` (the www re-point) was NOT
applied. The `www` route stays `ensemble/ensemble-ensem-dev-route` gen 2: single rule
`PathPrefix /` → `ensemble-live:9797`, no filters. `www.ensem.dev` has no public A record.
`httproute.yaml` at `6cfddf6` is committed, not applied.

**Repo-vs-live divergence (observed 2026-12-20 — recorded FOR the edge lane; no edge change
is prescribed or applied here).** The repo manifest's `httproute.yaml` (:43-53,
data-center-scripts) carries a `www` `PathPrefix /views/public` → `ensemble-views:9850`
rule, but it is NOT what is live: measured 2026-12-20 (HEAD-only), `www.ensem.dev` serves
`/views/public` from the MAIN (`9797`) — `/views/public/qa-app/entry.js` answers `404
application/json` on `www` while the same path is `200 application/javascript` on
`view.ensem.dev` (the sidecar-only root). Template-rendered pages self-contain their assets
and load on both hosts. The `www` route described above (gen 2, single rule) matches the
live state; the manifest's extra rule does not — reconciling it is the data-center-scripts
lane's call.

**Receipt.** `service/ensemble-views`, `endpoints/ensemble-views` (`192.168.1.151:9850`),
`ensemble-views-ensem-dev-route` (https listener) + `-redirect-to-https` (http listener) — both
`Accepted=True ResolvedRefs=True`. `6cfddf6` NOT applied; `www` route gen 2 untouched.

---

## (j) Promote, restart, rollback — the C4 carve-out (2026-12-19)

**What a promote does with this unit now: account for it, and nothing else.**
The **C4 carve-out — by cgroup leaf, never path-based** — removes a supervised
satellite pid from the owned-pid set at BOTH carve points
(`_supervision_owned_pids` in `scripts/upgrade/lib.sh` — the census — and the
Tier-1b `_classify` in `scripts/stop-ensemble.sh`; `restart.sh` has no stop
shape of its own, it delegates to `stop_via_stop_script`). Default leaf set =
`ensemble-views.service` only (`ENSEMBLE_SUPERVISION_SATELLITE_LEAVES`
overrides); the unit's BASE file must declare `PartOf=<our unit>` — strict,
fail-closed (a drop-in relationship key, masked, unreadable, unparsable or
missing unit ⇒ the pid stays owned). With a live satellite
`supervision_preflight` is `conforming`: the promote neither halts on it
(census / DUAL_FIGHT) nor signals it (the pid-scoped stop shapes skip it —
no TERM on its pid). Dated pointer: commission job `444af3e6`, board
`wi-a6590db9`; satellites merge `150db2d00`, 2026-12-19.

**Shape B — the user-bus satellite (extension 2026-12-19; devops `992dc578`,
build lane `c339af7d`).** The satellite's start unit moved to the USER bus: a
transient `ensemble-satellite-views@<self-env>.service` (cgroup leaf under
`user.slice/user-1000.slice/user@1000.service/app.slice/`, no unit file, no
`PartOf=`). The carve-out recognises it as a SECOND shape: anchored full-leaf
equality against `ensemble-satellite-views@<self-env>.service` with the
resolved `ENSEMBLE_SELF_ENV` (env → `INSTALL_DIR/.env` → auto-derive; leaf
segment only — `user@1000.service` / portals / other user units are never
matched, and unresolved/opt-out fails closed). It is admitted by census tier
1b (`releases/<ver>/ensemble-prod satellite-exec`, cwd = install) and carved
at both carve points like shape A.

**What is systemd, not the pipeline.** On a UNIT-MANAGED main stop/restart
the unit's own `PartOf=ensemble-main.service` propagates the operation (stop
unconditionally; restart as TRY-RESTART) and the `.wants` symlink
(`ensemble-main.service.wants/ensemble-views.service`) pulls the sidecar back
in on the main's start; the wrapper (`scripts/systemd/ensemble-views`)
resolves `<INSTALL_DIR>/current/ensemble-prod` at its OWN start. In the
PID-scope stop branch (no unit) the satellite is left untouched on the old
release — E10: left alone, the `stale-version` 503 answers.

**Pre-cutover caveat.** While `PartOf=ensemble-main.service` is still
declared, stop propagation is unconditional — NC1/NC2 literally hold
POST-cutover; that is why the plan's cutover is sequenced disable-first →
promote → verify.

**The fix does not apply to its own promote.** The live `.env` pins
`ENSEMBLE_UPGRADE_SCRIPTS_DIR` to the scripts-pin worktree and the pin ALWAYS
wins; `stage.sh` advances the pin at STAGE time. The already-staged
v0.32.92 / v0.32.93 run the pre-fix pin and still halt at 78 — for THAT
promote the operator stops the satellite first
(`systemctl stop ensemble-views.service`: dark window on `view.ensem.dev`
until the main's start pulls it back through the wants-link — do NOT
`disable` the unit). Full semantics, ceremony order, the merge→stage window
rule and the stale-satellite/retention HAZARD: `docs/runbooks/systemd-adoption.md`
§9.

---

## EVIDENCE / STATUS table

Transcribed from the APPLY STATUS blocks (first `2026-12-18T22:42Z`, second
`2026-12-18T23:1xZ`) + OPERATOR-HANDOVER. The first column of the post-start rows is the
HISTORICAL record (they were PENDING at 22:42Z, before the operator act); they are VERIFIED
as of the second block, and its receipts are the ones cited.

| Step | State (1st block, 22:42Z) | State (2nd block, 23:1xZ) | Receipt |
|---|---|---|---|
| 1 wrapper → install root | DONE | (unchanged) | mode 755, owner `nea:nea`, sha256 `38ad93e7…` == payload; payload untouched |
| 2a unit + drop-in | DONE | (unchanged) | unit 644 root sha `91bc7669…` == payload; drop-in 644 root with both `Environment=` lines |
| 2b daemon-reload | DONE | (unchanged) | `LoadState=loaded`, `FragmentPath`+`DropInPaths` set, `UnitFileState=disabled` |
| 2c start | REFUSED (agent) | DONE (operator) | operator start `22:56:21Z`, active + enabled; wants-link created; MainPID 941778, child 941853; both carry both env lines; `LISTEN 192.168.1.151:9850` |
| 3 ufw | pending (before the operator act) | DONE (VERIFIED) | rules 7–11: `9850/tcp ALLOW IN 192.168.1.101–105 # ensemble-views via envoy` (status + live chain) |
| 4 edge | pending (deliberately not applied while down) | DONE (VERIFIED) | `service/ensemble-views`, `endpoints/ensemble-views` (192.168.1.151:9850), two HTTPRoutes `Accepted=True ResolvedRefs=True`; `6cfddf6` NOT applied; `www` gen 2 untouched |
| 5 probes | pending | DONE (VERIFIED) | LAN + outside (Cloudflare) all green; write path proven (answer 200, commit 200, `creator_signal: queued`) |

**MAIN throughout:** active, `NRestarts=0` since `2026-12-18T22:31:34Z`, `current -> releases/v0.32.90`;
`www` route gen 2 untouched; 0 views objects on the edge before apply. No change to MAIN's unit,
release state, or `.env`.

---

## Named follow-ups (NOT implemented here)

1. **No promote/adopt step refreshes the install-root wrapper.** `adopt-unit.sh` has no
   `ensemble-views` arm (PREP-REPORT §2; unit header cites §7.5 "second template resolver"
   unimplemented). A FLAT install from a checkout (`scripts/deploy.sh` →
   `scripts/upgrade/executor_family.sh --install "$REPO_ROOT" "$INSTALL_DIR"`, deploy.sh:363)
   DOES place the family members (incl. `scripts/systemd/ensemble-views` and
   `scripts/systemd/ensemble-views.service`) under `<INSTALL_DIR>/scripts/systemd/` — what is
   missing is a PROMOTE/ADOPT step: `stage.sh:810` stages into the PAYLOAD, and `adopt-unit.sh`
   has no `ensemble-views` arm. Every promote that changes the wrapper must refresh the
   install-root copy from the new payload or it silently goes stale.
2. **MAIN carries no `FORWARDED_ALLOW_IPS` / `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT`.** The two
   processes differ on the trusted-proxy setting during the soak (DevOps-flagged; out of this
   commission's fences — no change to MAIN).
3. **The XFF append-vs-overwrite topology at the edge is UNVERIFIED.**
4. **`6cfddf6` (the www re-point) is committed, not applied.** Only the two new files present at tree `6cfddf6` (added in `e2715e7`) were
   applied; its `httproute.yaml` change stays unapplied.
5. **The design-time runbook's §4 FLIP (shared base URL + main restart) was NOT the executed
   path.** Here the base URL is unit-owned via the drop-in and the main is untouched.
6. **(OPTIONAL)** `Environment=PORT=9797` in the views drop-in would make `main_reachable`
   read true. Not applied, not requested, not a procedure step.
7. **SHELL VIEWS ARE SIDECAR-ONLY (devops-flagged, from note #3147).** During the soak the
   publish tool returns the `www` URL (the main's base); on `www` the shell page serves but its
   `qa-app` assets 404 (sidecar-only root), so a shell view renders nothing there — open shell
   views on `view.ensem.dev` only. Proposed: the shell page should name/redirect to its origin,
   or the publish tool should return the sidecar URL for `renderer=shell`.

---

## Cross-reference

- Design-time procedure (voice/structure model; NOT the executed path):
  `docs/runbooks/live-views-standalone.md`.
- Doctrine: `docs/guidelines/guideline-live-views-standalone.md`.
- Passcode lane deployment: `docs/runbooks/live-view-passcode-deployment.md`.
- Linux/VM systemd adoption: `docs/runbooks/systemd-adoption.md`.
- Deployment topology: `docs/deployment.md`.
- Satellite cutover (target model — USER-bus transient unit, start-time ensure):
  `docs/runbooks/satellites-cutover.md`.
- Plan set: `.agents/shared/planning/live-views-standalone-public-surface/`.
- DevOps receipts: `/home/nea/Code/data-center-scripts/.agents/shared/planning/view-ensem-dev-public-lane/`.
