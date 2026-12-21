# Live-View Passcode — Deployment Two-State Runbook (State A / State B)

**Commission:** *public passcode access for live views* — Phase 3 deliverable (D18,
`phase3-plan.md` T3.1). **ADR of record:** `.agents/shared/planning/live-view-passcode/architecture-recommendation.md`
(D3 exemption mechanism, D8 timeouts/rollout, V4 XFF, R2 over-broad = release blocker).

**The one-line contract this runbook exists to protect:**

> The public namespace is **exactly `PathPrefix /views/public`** — nothing narrower
> and nothing wider, in **every** deployment placement. The canonical passcode gate is
> **daemon-side** (in whichever process serves the lane); proxies are **pure
> passthrough**. Never exempt `/views` or `/api`.

**The two axes, and they compose.** State A / State B below are the **auth-front** axis (oauth2-proxy vs the in-house module). The **third placement** — ENSEMBLE-53's standalone public surface — moves the lane to its own process/port (`192.168.1.151:9850`); the namespace, the gate and the prefix discipline are UNCHANGED, only the address the edge routes to (and therefore the process the probe reads) differs. See `docs/runbooks/live-views-standalone.md` for the install/enable/flip acts; this runbook's drills still hold, with one substitution: wherever a probe reads `:9797`, the standalone placement's probe reads `:9850`.

---

## ⚠️ CEREMONY PRECONDITION — declare the front ONLY after pinning its XFH

**The live front is currently UNDECLARED, and Envoy's actual `X-Forwarded-Host`
emission is UNPINNED** (§1.1 — the operator notes do not pin it; *verify, don't
assume*).

Declaring the front post-promote (an `auth.allowed_origins` entry,
`auth.external_redirect_base`, or `live_views.external_base_url`) turns on the
**forwarded-VETO** (§1.1): every forwarded client-facing host must AGREE with the
declared anchor set. If the declaration does not match what Envoy actually emits,
**the lane 403s WHOLESALE — every browser form POST** (the interstitial renders,
but no customer can ever submit a passcode).

**Ceremony order (do not reorder):**

1. **Pin Envoy's ACTUAL `X-Forwarded-Host` output** on the `/views/public` rule —
   exact spelling AND port form (§3.4 drill **H2**).
2. **Declare the front** to match that output exactly (audience / external base /
   `live_views.external_base_url`).
3. **Re-run the ceremony probe** (§3.4 drill **H**) and archive the output.
4. Only then treat the front as declared.

**Leaving the front UNDECLARED is safe** and is today's live posture: with no
declaration the forwarded headers are inert — they can neither anchor nor veto
(§1.1).

---

## 0. THE namespace line

`PathPrefix /views/public` is the ONLY thing that must stay public across the
State A → State B migration.

What rides under the prefix (all of it, nothing else):

- the interstitial (`GET /views/public/<root>/<rel>`),
- the verify POST (same-URL POST — the only POST route in the entire `/views` surface),
- the view bytes + `?raw=1` mermaid-wrapper fetch,
- the gate-free mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js`.

What must NEVER ride it: `/views/<root>/<rel>` (the direct lane — OAuth-guarded, no
passcode), `/api/**` (the daemon API). `/views/livez` carries an existing PUBLIC
exact-path tag (State A pre-existing rule, untouched by this feature — exempting it
here is redundant and `oauth2-proxy` already lets it through by config), but
**`/views/assets/**` is NOT public and stays default-deny under auth-ON** — the
`/views/public/assets/mermaid/mermaid.min.js` alias under the public prefix is the
*only* unauthenticated asset path. This is pinned by `tests/integration/test_auth_public_lane_tag.py::TestAuthOnPublicLaneExemption::test_views_assets_stays_default_deny`
and `tests/integration/test_auth_public_lane_tag.py::TestAuthOnPublicLaneExemption::test_views_livez_unchanged_public_exact_tag`.

The prefix is a **frozen code constant**, not config: `PUBLIC_NAMESPACE = "/views/public"`
(`daemon/services/live_views.py:155`), with `public` a reserved root name
(`RESERVED_ROOT_NAMES`, guarded at config validation + service + route layers). The
daemon and the proxy YAML must agree byte-for-byte (D11/D15).

**Invariant (ADR §📌 DEPLOYMENT NOTE):** regardless of fronting layer — Envoy +
oauth2-proxy (State A), in-house OAuth2/OIDC module (State B), or direct — the gate for
`/views/public/*` is the daemon: per-IP token bucket → 10-strike durable lock → Fernet
verify → grant cookie → audit. Any proposal to re-authenticate or broaden this prefix
at a proxy must revisit the canonical-gate contract first.

### 0.1 The standalone placement (ENSEMBLE-53) — what changes and what does NOT

When the public surface runs as its OWN process (the same promoted binary under
`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`, bound to `192.168.1.151:9850`):

- **Changes:** the edge's `PathPrefix /views/public` rule points at **`192.168.1.151:9850`**
  (not the main's `9797`); the per-node `ufw` allow rules move to `9850`; the health probe
  becomes a DIRECT LAN probe of `http://192.168.1.151:9850/views/livez` (it answers the
  standalone's five-key body, `roots` dropped).
- **Does NOT change:** the namespace (still exactly `PathPrefix /views/public` and the
  same four things riding it), the daemon-side gate (the passcode tables are the same DB
  rows; the public process registers no auth middleware, so there is no exemption to
  apply), the `/views/assets/**` default-deny, and the direct lane's OAuth guard.
- **The role and the bind come from the ENVIRONMENT (the unit), never the shared
  `config.yaml`** — a yaml `standalone_role` / `standalone_bind_*` is IGNORED and
  reported loudly at boot. The `live_views.external_base_url` flip still uses the shared
  yaml key (the standalone runbook §4).
- **The main's 410 fence is PHASE B and is NOT mounted in this release** — until it
  lands, the main also serves `/views/public`; the split is a routing split, not yet a
  refusal.

---

## 1. State A — external middle OAuth2 door (SHIP-TIME)

> **ANNOTATION (2026-12-20, ENSEMBLE-53 step 4 — current state).** The topology paragraph
> below is the STATE-A record and is kept verbatim. Measured 2026-12-20 (HEAD-only): the
> public passcode lane answers on **`view.ensem.dev`** (`PathPrefix /views/public` →
> `ensemble-views:9850`; every other path there — the direct lane `/views/<root>/<path>`,
> `/views/livez`, `/api/*` — is 404), and `www.ensem.dev` serves the private chain whose
> direct lane answers **302 → `/api/auth/login?return_to=…`** — the daemon's OWN auth module
> (auth ON) fronts it, i.e. the live front has moved past the external middle door this
> section describes. `www.ensem.dev` remains the AUTHENTICATED lane's origin (the
> `authenticated_base_url` of the 2026-12-20 flip); the public SHARE entry point is
> `view.ensem.dev` (§1.7).

Today's topology: k8s Envoy Gateway + oauth2-proxy v7.6.0 (Casdoor OIDC) at
`door.ensem.dev` in front of `www.ensem.dev`. The daemon sits behind
Service `ensemble-live:9797`; oauth2-proxy already upstreams to it
(`oauth2-proxy.yaml:27`). The State A change is **ONE HTTPRoute rule, ordered FIRST**
(before the catch-all), routing `/views/public` **direct-to-backend**, bypassing
oauth2-proxy. Gateway API HTTPRoute rules are first-match-wins. House precedent:
the per-path `/v1` bypass in `infranstructure/k8s/llmproxy/rancher-local-ensem-dev/llm.ensem.dev-httproute.yaml:20-36`
(data-center-scripts repo).

### 1.1 The origin gate — veto model (REQUIRED PROPERTY — T3.1-HOST; rewritten 2026-11-09)

The verify POST runs the navigation-correct origin gate
(`_same_host_origin_check`, `daemon/routers/live_views.py:1378`). It is **NOT** a
raw `Host`-vs-`Origin` string inequality any more — that shape was the G2.7
DNS-rebinding hole (an attacker who controls both the rebound `Host` and the page
origin could self-match and mint a full view grant). The current model:

- **Anchors come from operator configuration ONLY** —
  - the **operator audience** (`auth.allowed_origins` + `auth.external_redirect_base`
    + the one-shot `live_view_external_base_url_fallback` copy — parsed by
    `parse_operator_audience`, `daemon/auth/cookie.py:332`);
  - the **declared base hosts** (`live_views.external_base_url`, read through the
    read-only `LiveViewsService.declared_external_base_url` seam);
  - the **peer-gated exact-loopback carve** — the `Host` name must be an EXACT
    loopback spelling (`localhost` / `127.0.0.1` / `::1` — lookalikes such as
    `localhost.evil.example` do NOT qualify) **and** the TCP peer must be loopback
    (a remote rebinding victim can never connect *from* loopback).
- **The raw client `Host` header is NEVER an unconditional anchor.** It anchors
  only when its name is operator-vouched (audience ∪ declared bases) or via the
  loopback carve.
- **Forwarded-derived values VETO, they never vouch.** The first
  `X-Forwarded-Host` value and the first RFC 7239 `Forwarded` element's `host=`
  **never enter the anchor set**. In a **declared** front they must **AGREE** with
  the declared anchor set (case-insensitive, trailing-dot normalized on both sides,
  ports by the `_host_matches` discipline). A disagreement leaves the request
  **unvouched** ⇒ the anchor set is empty ⇒ any real `Origin` ⇒ **403**.
- **`Origin` absent ⇒ allow. `Origin: null` ⇒ allow** — unless the browser attests
  `Sec-Fetch-Site: cross-site` (browser-set, JS-unforgeable). Absent/`null` never
  reaches the anchor comparison at all.

**Host preservation is still REQUIRED** — not as a raw comparison any more, but as
a precondition of the vouch: the `Host` the daemon receives must be the
**client-visible** host — the customer-facing public name, **`view.ensem.dev`** since the
2026-12-20 base flip (before the flip the lane answered on `www.ensem.dev`) — because that
is the name the audience /
declared-base vouch is keyed on. A Host rewrite to an internal name makes the
vouch fail → **every legit verify 403s**. **Flip consequence:** after the flip the declared
anchor set carries `view.ensem.dev` (the one-shot auth copy + the declared base) and `www`
leaves it — a verify POST presenting `Host`/`Origin: https://www.ensem.dev` is UNVOUCHED
(403) unless the operator keeps `www` in `auth.allowed_origins`.

> ⚠️ **This property is NOT stated by Envoy Gateway defaults in the operator notes**
> (`state-a-proxy-apply.md` does not pin Envoy's Host behavior) — it is therefore a
> **REQUIRED property with an explicit ceremony-time verification step** (§3 drill
> step H), not an assumed silent default. Envoy Gateway's HTTPRoute handling
> traditionally preserves the original Host, but **verify, don't assume**. If the
> ceremony check fails, fix at the proxy (preserve Host on the `/views/public` rule)
> — never by loosening the daemon-side gate.

The same requirement carries into State B (§2.2): the in-house auth module must
equally preserve Host.

#### 1.1.1 Operator contract — declared fronts (multi-vhost)

- The declared base must **AGREE with the front's client-facing host / XFH,
  including the PORT FORM**. The agreement check compares ports with the
  `_host_matches` discipline: two explicit ports must be **equal**, a portless side
  elides. Declare the base with the port the front actually serves.
- An **undeclared extra vhost** ⇒ **403 with ZERO passcode strikes**. The veto
  fires at the origin gate (gate #4), which **precedes** form parsing and the
  constant-time compare ⇒ no strike is consumed. It **does burn one rate-limiter
  slot** (the per-IP bucket is gate #1, ahead of the origin gate) ⇒ a vhost
  mismatch can throttle that IP, but it can never lock a shared view.
- **Remedy = DECLARATION** (audience / external base /
  `live_views.external_base_url`) — **never a client-side workaround**.

#### 1.1.2 Comparison primitives — accurate status of the loop-2 changes

FIVE comparison primitives are **byte-identical** to the pre-lane implementation:
`_same_host_origin_check` (`:1378`), `_host_matches` (`:998`),
`_origin_url_host_port` (`:923`), `_views_exact_loopback_name` (`:1039`),
`_authority_host_port` (`:884`).

> **CORRECTION (2026-11-09).** An earlier lane report claimed *all* comparison
> primitives were byte-identical — **that was wrong**. `_www_equivalent` (`:950`)
> **DID change** in loop 2: it is now a benign **symmetric** fold applied to **both**
> operands — it routes through the new `_views_host_key` (`:1021` — lowercase plus
> trailing-dot strip) before the single `www.` strip. Symmetric ⇒ neither operand is
> treated differently from the other; the only semantic effect is that the FQDN
> trailing-dot form (`example.com.`) now folds like `example.com`.

### 1.2 The exact YAML diff (D16 — folded VERBATIM from the operator notes)

Manifest: `infranstructure/k8s/ensemble/httproute.yaml` in the **data-center-scripts**
repo (`/home/nea/Code/data-center-scripts`, branch
`feature/ensemble-views-public-exemption`, commit `e198005816015ba82938e71d49dfc2d4614d77be`,
base `latest` @ `0b631c2`; object hash pre `59335b2` → post `3611932`).

```diff
diff --git a/infranstructure/k8s/ensemble/httproute.yaml b/infranstructure/k8s/ensemble/httproute.yaml
index 59335b2..3611932 100644
--- a/infranstructure/k8s/ensemble/httproute.yaml
+++ b/infranstructure/k8s/ensemble/httproute.yaml
@@ -1,7 +1,9 @@
 # www.ensem.dev -> ensemble-vm live UI/API, all paths guarded by oauth2-proxy.
 # Listener sectionName https-gateway-ensem-dev (*.ensem.dev, cert ensem-dev-cert).
-# NOTE: unlike llm-ensem-dev-route, there is NO direct-to-backend rule — the
-# ensemble daemon API is unauthenticated, so everything flows through the guard.
+# NOTE: one NARROW direct-to-backend exemption exists (mirrors llm-ensem-dev-route's
+# per-path bypass): /views/public ONLY — the passcode-gated live-view public lane,
+# whose canonical gate is daemon-side. Everything else — the ensemble daemon API,
+# /views (non-public), /api — stays behind the oauth2-proxy guard.
 apiVersion: gateway.networking.k8s.io/v1
 kind: HTTPRoute
 metadata:
@@ -14,6 +16,20 @@ spec:
       namespace: gateway
       sectionName: https-gateway-ensem-dev
   rules:
+    # Public live-view lane — canonical passcode gate is daemon-side; this rule is
+    # pure passthrough that bypasses oauth2-proxy. PathPrefix /views/public ONLY
+    # (never /views bare, never /api). Timeout 5m (small-file serving) — the
+    # catch-all below keeps the 30m SSE budget.
+    - matches:
+        - path:
+            type: PathPrefix
+            value: /views/public
+      backendRefs:
+        - name: ensemble-live
+          port: 9797
+      timeouts:
+        request: 5m
+    # Everything else stays OAuth-guarded (daemon API, /views non-public, /api).
     - backendRefs:
         - name: oauth2-proxy
           port: 4180
```

> **ANNOTATION (2026-12-20, ENSEMBLE-53 step 4).** The header comment inside the diff
> above is the State-A design-time record ("all paths guarded by oauth2-proxy") and stays
> as written. Measured 2026-12-20 (HEAD-only): the `/views/public` prefix answers on
> **`view.ensem.dev`** → `ensemble-views:9850`, and `www.ensem.dev` is the private
> authenticated chain behind the daemon's own auth (its direct lane 302s to
> `/api/auth/login?return_to=…`). The repo manifest's `www` `/views/public` → 9850 rule
> (`httproute.yaml:43-53`, data-center-scripts) is committed but is NOT what is live —
> reported to the edge lane as an observation; this runbook prescribes and applies no edge
> change.

**Verbatim new rule** (the single load-bearing addition, `rules[0]`, ordered BEFORE
the catch-all):

```yaml
    - matches:
        - path:
            type: PathPrefix
            value: /views/public
      backendRefs:
        - name: ensemble-live
          port: 9797
      timeouts:
        request: 5m
```

Shape provenance: ADR D8 (`architecture-recommendation.md:90-107`); namespace
discipline D15; timeout 5m per ADR D8 (30m recorded as an acceptable planner-tunable;
the call is 5m — the 30m catch-all below keeps the SSE budget). Backend identity is
UNCHANGED infra: `Service ensemble-live` (selectorless, `clusterIP: None`) with manual
Endpoints → `192.168.1.151:9797` (`infranstructure/k8s/ensemble/endpoint.yaml`). The
new rule points at the **same** backend oauth2-proxy already upstreams to — the public
lane and the OAuth-guarded lane share the identical daemon process; only the proxy hop
differs. No new infra.

### 1.3 THE CEREMONY — merge + apply + drill (quote-faithful, T3.1-CEREMONY)

The infra manifest **stays on its BRANCH** (`feature/ensemble-views-public-exemption`,
commit `e198005816…`) **until the user's promote ceremony.** It is NOT applied now.

**Invariant:** *data-center-scripts `latest` == what's applied to the cluster.* The
apply command below reads the file from the **working tree** — it therefore assumes
the rule is already in the tree. That is why the **merge step is EXPLICIT and comes
FIRST**; skipping it applies a tree without the rule (no-op apply) or, worse, applies
a stale tree.

**Ceremony sequence (at the user's promote ceremony):**

1. **MERGE the manifest branch into `latest`** (explicit step — do not skip):

   ```bash
   git -C /home/nea/Code/data-center-scripts merge --no-ff feature/ensemble-views-public-exemption
   ```

   (Brings commit `e198005816015ba82938e71d49dfc2d4614d77be` — the D16 HTTPRoute
   rule — into `latest`, restoring the invariant *latest == applied*.)

2. **APPLY per the operator notes** (§1.4 below / `state-a-proxy-apply.md` §3) —
   `kubectl diff` first, then `kubectl apply -f infranstructure/k8s/ensemble/httproute.yaml`.

3. **RUN the T3.3 XFF drill** (§3 below — the 3-outcome XFF pin, procedure folded
   VERBATIM from `state-a-proxy-apply.md` §5) plus the AC14 gates (§1.5) and the
   Host-preservation assertion (§1.1/§3 step H).

### 1.4 Apply + verify (folded VERBATIM from `state-a-proxy-apply.md` §3)

Applied from the main data-center-scripts checkout (after the §1.3 merge, branch
`latest`). Verify context FIRST:

```bash
# 0. confirm you are pointed at the ensem-dev cluster (NOT prod)
kubectl config current-context

# 1. server-side dry-run + diff (no mutation) — review before applying
kubectl diff -f infranstructure/k8s/ensemble/httproute.yaml

# 2. apply the manifest (declarative; no pod restarts — pure route change)
kubectl apply -f infranstructure/k8s/ensemble/httproute.yaml

# 3. confirm rule ORDER: /views/public rule must precede the catch-all
kubectl get httproute ensemble-ensem-dev-route -n ensemble -o yaml \
  | grep -nE 'name: (ensemble-ensem-dev-route|oauth2-proxy|ensemble-live)|value: /views/public|request:'
```

**Post-apply gate check (per T3.2 acceptance / AC14):**

```bash
# unauthenticated public path → reaches daemon directly (interstitial / uniform-404), NO redirect to door.ensem.dev
curl -sSI https://view.ensem.dev/views/public/<root>/<file> | head -20

# every other path still redirects to the OAuth door
curl -sSI https://www.ensem.dev/views/<root>/<file> | head -20   # → 302 to door.ensem.dev
curl -sSI https://www.ensem.dev/api/instances | head -20          # → 302 to door.ensem.dev
```

> **ANNOTATION (2026-12-20, ENSEMBLE-53 step 4).** The PUBLIC-lane probe above runs on
> **`view.ensem.dev`** — the public name forwards ONLY `PathPrefix /views/public` (the
> direct lane, `/views/livez` and `/api/*` are 404 there, measured). The DIRECT-lane and
> `/api` probes STAY on **`www.ensem.dev`**: that is the private/authenticated chain and
> the only host where those paths answer (measured 2026-12-20: `www`'s direct lane →
> **302 → `/api/auth/login?return_to=…`**, behind the daemon's own auth — the live front is
> the in-house module, not the State-A door; `door.ensem.dev` above is the State-A
> expectation, kept as written).

Acceptance: `/views/public/...` answers **200 (interstitial) / 404 (uniform) from the
daemon** — NOT a 302 to `door.ensem.dev`. Every other path **302s to the OAuth door**.

### 1.5 Rollout / rollback (folded VERBATIM from `state-a-proxy-apply.md` §4)

Route-only change — **no pod restarts, no data**. Rollout = `kubectl apply` (§1.4).
Rollback, two equivalent paths:

```bash
# (a) revert the single file to the prior revision and re-apply
git revert e198005816015ba82938e71d49dfc2d4614d77be --no-edit
kubectl apply -f infranstructure/k8s/ensemble/httproute.yaml

# (b) or apply the pre-edit object directly
git show 0b631c2:infranstructure/k8s/ensemble/httproute.yaml > /tmp/httproute.pre.yaml
kubectl apply -f /tmp/httproute.pre.yaml
```

Rollback effect: public URLs **fail CLOSED** into the Casdoor login (availability loss
only, no security regression) — rule missing is a safe failure mode (ADR D8 §Failure
modes).

### 1.6 State A scope guard (release-blocker rule — folded VERBATIM)

The exemption is **exactly** `PathPrefix /views/public` — **nothing wider, ever.**

- ❌ **NEVER** exempt `/views` (bare) — non-public views carry no passcode; OAuth is
  their only guard.
- ❌ **NEVER** exempt `/api` — the daemon API is unauthenticated at the app layer.
- ✅ Only `/views/public/*` (interstitial, verify POST, view bytes, `?raw=1`, and the
  `assets/mermaid/mermaid.min.js` alias) rides the direct lane.
- An over-broad rule (`/views`) strips OAuth from passcode-less views with no
  compensating control → **release blocker** (ADR R2, `architecture-recommendation.md:138-142`).

### 1.7 State A secure-context note (folded VERBATIM from `state-a-proxy-apply.md` §6)

- **Correct public entry point:** `https://view.ensem.dev/views/public/<root>/<path>` —
  HTTPS at the edge, so the grant cookie (`HttpOnly; Secure; SameSite=Lax`, 24h) is
  stored normally. (The public name since the 2026-12-20 base flip; before the flip the
  lane was shared on `www.ensem.dev`, which is now the private/authenticated chain.)
- **Caveat — direct plain-HTTP LAN access:** hitting the serving process directly at
  `http://192.168.1.151:9797/views/public/...` (the main, single-port placement) or
  `http://192.168.1.151:9850/views/public/...` (the standalone placement) is a
  **non-secure context**; the browser
  will **refuse to store the `Secure` grant cookie**, so verification appears to
  "not stick" and the interstitial re-renders on each request. This is **expected**
  behavior, not a bug.
  - The public lane renders an explicit **"secure context required"** message in this
    case (`_render_secure_context_page`, `daemon/routers/live_views.py:671`; ADR D6:79)
    — it **NEVER** issues a redirect loop.
  - LAN direct access is a diagnostics/ops path only; end users must use the
    `https://view.ensem.dev/...` URL. When State B lands, the same HTTPS-at-edge
    requirement holds. (Measured 2026-12-20: the private chain's front IS the in-house
    module — `www.ensem.dev`'s direct lane answers 302 → `/api/auth/login?return_to=…`.)

---

## 2. State B — in-house OAuth2/OIDC module (LATER, user-driven manual migration)

State B = the user manually drops the middle server (Envoy Gateway + oauth2-proxy)
and enables the in-house OAuth2 module (`auth.enabled`, default OFF,
`daemon/config.py:2881`).

### 2.1 State B checklist — NO operator action

**There is NO operator step. The exemption is code-seeded and ships active:**

- `tag_routes_by_path(app, path_prefix="/views/public")` is called at the
  `create_app` registration site **AFTER** `include_router`
  (`daemon/api.py:4205`, after the include at `:4180`) — the code-seeded PUBLIC
  prefix tag (ADR D3:43-50). The pre-`include_router` PUBLIC **exact**-tag loop
  (`daemon/api.py:3610-3648`) is untouched and orthogonal.
- The machinery (`daemon/auth/route_meta.py:66-100`) prefix-tags the route table;
  `AuthMiddleware` consumes tagged resolution **before** session validation
  (`daemon/middleware/auth.py:328-335`) — `/views/public/*` passes the middleware,
  everything else default-denies.
- **`auth.anonymous_view_paths` ships EMPTY and STAYS EMPTY** (default `()`,
  `daemon/config.py:2997-2999`). It is NOT the mechanism — it remains the reserved
  v2 `view_shares` seam and the S-19 regression cage. Do not set it for this feature;
  mis-setting it widens the hole and is exactly what ADR D3 rejected.

**State B verify (auth-ON smoke):** boot with `auth.enabled=true` and
`anonymous_view_paths` untouched; then:

| Probe | Expected | Why |
|---|---|---|
| `GET /views/public/<root>/<file>` | daemon answer (interstitial 200 / uniform 404) — **no** 302 to `/api/auth/login` | code-seeded prefix tag passes `AuthMiddleware` |
| `GET /views/<root>/<file>` (direct lane) | **302 → `/api/auth/login?return_to=…`** (browser) — default-deny | direct lane stays OAuth-guarded |
| `GET /views/livez` | 200 (PUBLIC exact tag) | unaffected |
| `GET /views/assets/...` | **401** (default-deny) — `/views/assets/*` is NOT public; only `/views/public/assets/...` is | direct asset path stays protected (pinned by `test_views_assets_stays_default_deny` in `tests/integration/test_auth_public_lane_tag.py`) |

Executed drill + transcript: **§3.3 (State B dry-run) — DONE locally, evidence at
`.agents/shared/planning/live-view-passcode/evidence/`.**

### 2.2 State B Host-preservation (REQUIRED PROPERTY — T3.1-HOST)

The origin gate (§1.1 — veto model) applies unchanged in State B: the **in-house
auth module must preserve the `Host` header** (no internal-name rewrite) on requests
it passes through, or every legit verify POST 403s — the vouch that admits a
same-origin request is keyed on the **client-visible** host name (operator audience ∪
declared bases ∪ the peer-gated loopback carve), so a rewritten internal name is not
vouched. Whatever fronts the daemon in State B (in-house OIDC middleware, plain TLS
terminator, direct bind), the property is:

> `Host` seen by the daemon == the host in the customer's browser URL bar.

If State B introduces any proxy hop, add the §3 step-H Host assertion to that hop's
acceptance checklist.

---

## 3. Drills (T3.3)

### 3.1 Drill (i) — State A anonymous customer path (CEREMONY-TIME, cluster-side)

Execute after §1.3 step 2, as part of step 3:

1. `curl -sS https://view.ensem.dev/views/public/<root>/<file> -D - -o /dev/null`
   → interstitial renders (HTTP 200, zero-JS HTML), **no OAuth redirect**.
   (Host moved to `view.ensem.dev` by the 2026-12-20 base flip — the public name; the
   probe shape is unchanged.)
2. Wrong code ×10 (POST the form field to the same URL) → **locked page** (HTTP 200
   with the locked notice — locked-page semantics are HTTP 200 by DECISION, ADR V3;
   NOT 423/404. Pre-lock, unminted/garbage paths stay uniform 404).
3. Fresh link after `view_link(refresh=True)` (regeneration clears the lock, bumps
   generation, revokes outstanding grants) → interstitial → correct code → view bytes.

### 3.2 Drill (ii) — State A OAuth path (CEREMONY-TIME, cluster-side)

`curl -sSI https://www.ensem.dev/views/<root>/<file>` → **302 to `door.ensem.dev`**
(requirement 5 at the proxy layer: the direct lane still demands OAuth).
Also spot-check `/api/instances` → 302 to the door. (AC14.)
**These DIRECT-lane probes STAY on `www.ensem.dev`** (measured 2026-12-20: the direct lane
is alive there — 302 → `/api/auth/login?return_to=…` behind the daemon's own auth), because
`view.ensem.dev` forwards ONLY `PathPrefix /views/public` and 404s the direct lane — running
this probe on the public name would prove nothing. The `door.ensem.dev` expectation is the
State-A shape, kept as written; the live front on the private chain is the in-house module.

### 3.3 Drill (iii) — State B dry-run (EXECUTED LOCALLY 2026-10-17 — evidence archived)

**Procedure (reproducible):** worktree `/home/nea/ensemble-src-wt-liveview-passcode`
(branch `feature/live-view-passcode`), fenced `.env` (dev PG `ensemble_dev` @
`127.0.0.1:5432`, `DAEMON_PORT=8079`), fresh drill-only `SYSTEM_ENCRYPTION_KEY`
(NOT the live key), `ENSEMBLE_AUTH_ENABLED=true` with placeholder OIDC values
(discovery fetch is deferred/WARN-only), `ENSEMBLE_LIVE_VIEWS_ROOTS` pinned to a
drill-local filesystem root, `anonymous_view_paths` left EMPTY (the whole point),
bounded-timeout boot, curl sequence, clean shutdown.

**Executed transcript:** `.agents/shared/planning/live-view-passcode/evidence/state-b-dry-run-transcript.md`
(drill script: `evidence/state-b-dry-run.sh`; boot log: `evidence/state-b-boot.log`).
**Outcome (2026-10-17, HEAD `b683a545e`): ALL PROBES PASS** — boot log derives
`/views/public/{root_name}/{rel_path:path}` into the middleware's public path set;
unminted public path → uniform 404 from the daemon (NOT a login redirect); cross-host
Origin verify → 403; plain-HTTP correct-code verify → "Secure connection required"
page, no cookie, no redirect loop; edge-emulated (`X-Forwarded-Proto: https`) correct
verify → 303 + `view_grant` cookie → bytes through the gate; direct lane + `/api/*`
→ 302 to `/api/auth/login`. **No daemon defect surfaced; zero daemon code changes in P3.**

**Loopback exemption (behavior update):** the "Secure connection required" outcome
above is now loopback-scoped. A plain-HTTP public-lane request whose `Host` (after
port-strip — IPv6 bracket form included — and lowercasing) is exactly `localhost`,
`127.0.0.1`, `::1`, or `::ffff:127.0.0.1` is **served over plain HTTP** only when the
TCP peer is also loopback — the exemption keys on BOTH a loopback `Host` and a loopback
transport peer, so a remote client spelling `Host: localhost` on a plain-HTTP
LAN-exposed deployment does NOT match and still receives the HTTPS rejection; every
non-loopback Host still gets the unchanged HTTPS rejection, and the passcode gate is
unchanged — a valid code is still required on loopback HTTP. Passcode + lockout remain
the access control; prefer binding to `127.0.0.1` or enabling TLS when exposing the
daemon on a LAN.

**XFF-trust qualification (same-host reverse proxy):** the "does NOT match remotely"
statement above is unconditional only for a DIRECT connection, and is FALSE under a
same-host reverse proxy — uvicorn defaults to `proxy_headers=True` with
`forwarded_allow_ips` resolving to `127.0.0.1`, so for a request arriving from the
loopback proxy the daemon rewrites the peer it exposes to the application
(`scope["client"]`) from the request's `X-Forwarded-For`, making the forwarded client
peer — not the proxy socket — what the exemption gate sees, and the exemption therefore
follows the proxy's `X-Forwarded-For` handling. Such a proxy MUST **APPEND** to (never
pass through verbatim) any client-supplied `X-Forwarded-For`: a pass-through proxy lets a
remote caller present `X-Forwarded-For: 127.0.0.1` and claim the exemption, whereas an
appending proxy contributes the real client address as the rightmost (most recently
appended) untrusted hop — the one the daemon selects — so the request is rejected as
expected.

**Host-preservation assertion (local counterpart of §3 step H):** the verify POST is
exercised with (a) a **vouched same-origin** `Origin` — the inbound `Host` and the
`Origin` name the same host **and** that host is vouched (an audience entry, a
declared base, or the loopback carve with a loopback peer) → the request proceeds
past the origin gate into the passcode comparison (deny/allow as coded); and (b) an
`Origin` naming a host that is **neither vouched nor declared**
(`http://evil.example`) → **403** — proving the gate fires on a present `Origin` and
that the raw inbound `Host` alone vouches for nothing (G2.7 hardening). In State A/B
production the equivalent assertion is: **the proxy must preserve Host so legit
requests land in case (a), never case (b).**
### 3.4 Drill step H — Host-preservation + XFF pin (CEREMONY-TIME, cluster-side)

After the §1.3 apply, run BOTH pins once and archive the outputs with the ceremony
evidence:

**H — Host preservation** (REQUIRED property, §1.1 — Envoy behavior is NOT pre-pinned
in the operator notes):

```bash
# Vouched same-origin verify probe: Origin host == Host header the daemon
# should receive, and that host must be vouched (audience / declared base /
# loopback carve).
# Mint a view first (view_link), then:
curl -sS 'https://view.ensem.dev/views/public/<root>/<file>' \
  -X POST -d 'passcode=wrong-on-purpose' \
  -H 'Origin: https://view.ensem.dev' -D - -o /dev/null
# EXPECT: NOT 403 — a 200 (interstitial/locked re-render) or the deny path
# (strike/bucket). A 403 here = the vouch FAILED — the Host was rewritten in
# flight (internal name), or the audience / declared base does not cover this
# host → STOP and fix at the proxy (preserve Host) or declare the front
# (§1.1.1); do NOT loosen the daemon gate.
# (Hosts moved to view.ensem.dev by the 2026-12-20 base flip: the public lane
# answers there and post-flip the declared anchor set carries view.ensem.dev —
# an Origin of https://www.ensem.dev is UNVOUCHED unless the operator keeps www
# in auth.allowed_origins, so run H against the name the customer actually uses.)
```

**H2 — `X-Forwarded-Host` emission pin (REQUIRED BEFORE DECLARING THE FRONT —
§"CEREMONY PRECONDITION")**

Envoy's `X-Forwarded-Host` output is **not** pinned by the operator notes, and it
becomes load-bearing the moment the front is DECLARED (§1.1.1): a forwarded value
that disagrees with the declared anchor set vetoes the request ⇒ 403 wholesale.
Pin it BEFORE declaring:

```bash
# What does Envoy actually send as X-Forwarded-Host on the /views/public rule?
# (read-only probe — the passcode gate is not the subject here)
curl -sS 'https://view.ensem.dev/views/public/<root>/<file>' \
  -H 'Origin: https://view.ensem.dev' -D - -o /dev/null | grep -i 'x-forwarded-host'
# EXPECT: exactly ONE client-facing host, spelling AND port form matching the
# declaration you are about to make. Absent header, an internal name, a
# rewritten port, or a comma-list whose FIRST value is not the client-facing
# host => DO NOT declare the front yet (fix the proxy rule first).
```

Declare the front to match that output **exactly** (§1.1.1), then re-run **H**.

**X — XFF 3-outcome pin** (folded VERBATIM from `state-a-proxy-apply.md` §5;
ADR V4 / D7 rightmost-XFF keying, `daemon/routers/live_views.py:690-711`):

> ⚠️ **UNVERIFIED-until-applied.** The daemon rate-limiter keys its per-IP bucket on
> the **RIGHTMOST** `X-Forwarded-For` entry else the socket peer. That choice is only
> correct if Envoy **appends** the immediate peer to XFF (so the rightmost entry = the
> address our proxy saw) rather than **overwriting** it. Empirically pin at this drill.

```bash
# 1. Send a request with an attacker-supplied leftmost XFF through the public lane.
#    Public lane is daemon-reachable — a strike/limiter probe on a minted view exposes the key.
curl -sS https://view.ensem.dev/views/public/<root>/<file> \
  -H 'X-Forwarded-For: 10.0.0.1' -D - -o /dev/null

# 2. From the daemon side (live :9797), read what the app actually received:
#    - if XFF == "<spoofed-leftmost>, <real-client>"  → Envoy APPENDS → rightmost-keying is CORRECT (proceed)
#    - if XFF == "<real-client>"                       → Envoy OVERWRITES → appends-once == overwrite,
#                                                         single entry, rightmost == leftmost (still safe)
#    - if XFF == "<spoofed-leftmost>"                  → Envoy TRUSTS client XFF verbatim → keying is
#                                                         SPOOFABLE → STOP, report (limiter void; durable
#                                                         strike lock remains the backstop per ADR V6)
```

All three outcomes leave the 10-strike durable lock as the harder backstop — the
limiter is a soft front (fail-open, ADR V6). Degradation direction is over-throttle,
never bypass. Also record at the drill: (i) interstitial renders with no OAuth
redirect; (ii) wrong code ×10 → locked page; (iii) fresh link after refresh → renders;
(iv) `/views/<root>/<file>` still demands OAuth (AC14 / requirement 5).

---

## 4. Couplings & operational caveats

### 4.1 `SYSTEM_ENCRYPTION_KEY` rotation (R4 walk — three victims, by design)

Rotating `SYSTEM_ENCRYPTION_KEY` without the live-view walk:

1. **kills every passcode row** (`live_view_passcodes.wrapped_passcode` is Fernet
   ciphertext under the old key → `ViewPasscodeRotationRequired` on next verify;
   customers see the interstitial's generic error, never a 500; owners recover via
   `view_link(refresh=True)` → regenerate);
2. **kills every outstanding grant cookie** (grant tokens are Fernet under the same
   key; old cookies fail validation → interstitial re-renders — fail-closed, no
   dangling access);
3. **breaks historical `ip_hmac` correlation BY DESIGN** (audit IPs are keyed-HMAC
   under a domain-separated key derived from `SYSTEM_ENCRYPTION_KEY`; rotation changes
   the derived key → cross-period correlation becomes impossible; raw IPs were never
   stored and cannot be re-computed — accepted audit trade, ADR D9:117).

The rotation ceremony (`SYSTEM_ENCRYPTION_KEY` coupling note in the critical notes /
agent-secrets plan) MUST re-encrypt the `live_view_passcodes` walk alongside the
`db_connections` walk; outstanding grant cookies are intentionally NOT migrated
(they die — re-verify required).

### 4.2 In-memory bucket restart caveat (ADR R6/V6)

The per-IP token bucket is **in-memory** (single-VM assumption): a daemon restart
clears all buckets — each attacker gets one fresh burst. **The durable 10-strike
lock (PG-backed row columns) is the authoritative abuse control**, and it survives
restarts. Fail-open on limiter-internal error (loud log) — a limiter bug must not
brick the lane; degradation direction is over-throttle, never bypass.

### 4.3 Locked-page semantics (D10 / ADR V3)

A locked view renders the "locked — ask for a fresh link" page with **HTTP 200** (not
423/404 — DECIDED; browser-UX posture, sign-off ADR D2/R11). Pre-lock, the
unminted/unknown-path class stays **uniform 404** (`_uniform_404`). Existence
disclosure of the locked state is a consciously accepted, explicitly adjudicated
extension (D10). Recovery is owner-side only: `view_link(refresh=True)` (regenerate +
clear lock + revoke grants). Idempotent `view_link` without `refresh` does NOT clear
an active lock (S1).

### 4.4 Envoy XFF append/overwrite behavior (ADR V4)

The limiter keys on the **rightmost XFF entry else socket peer**
(`daemon/routers/live_views.py:690-711`). Correct under append OR overwrite-once
topologies; spoofable only if a proxy trusts client-supplied XFF verbatim. The §3.4
X-pin settles which topology State A actually is — **empirically, at the ceremony,
never by assumption.**

---

## 5. Explicit warning — the direct lane stays OAuth-guarded (ADR R2)

> **`/views/<root>/<path>` (the direct lane) is and remains OAuth-guarded in BOTH
> states. NEVER exempt `/views` or `/api` at any proxy layer, ever.**
>
> Non-public live views carry no passcode — OAuth is their ONLY guard. `/api` is
> unauthenticated at the app layer by design. An over-broad exemption strips OAuth
> from passcode-less views with no compensating control → **RELEASE BLOCKER**
> (ADR R2). The public namespace is exactly `PathPrefix /views/public` — if a diff
> proposes widening it, refuse the diff and re-read §0.

---

## 6. Cross-references

- Plan pack: `.agents/shared/planning/live-view-passcode/` — `phase3-plan.md`
  (T3.1–T3.4), `decisions.md` (D15–D18, D-A1 fold), `architecture-recommendation.md`
  (ADR of record: D3, D7, D8, D9, V4, R2), `state-a-proxy-apply.md` (operator notes —
  the verbatim source of §1.2/§1.4/§1.5/§1.7/§3.4-X).
- State A manifest commit: `e198005816015ba82938e71d49dfc2d4614d77be`
  (branch `feature/ensemble-views-public-exemption`, data-center-scripts repo —
  NOT applied until the §1.3 ceremony).
- Subsystem summary + operator smoke: `docs/runbooks/live-views.md` §9.
- The standalone placement (own process / own port, install → flip → rollback):
  `docs/runbooks/live-views-standalone.md`; doctrine:
  `docs/guidelines/guideline-live-views-standalone.md`.
- Code anchors (verified at HEAD `b683a545e`): `PUBLIC_NAMESPACE`
  (`daemon/services/live_views.py:155`); prefix tag call
  (`daemon/api.py:4205`, after `include_router` `:4180`); PUBLIC exact-tag loop
  (`daemon/api.py:3610-3648`); tagged resolution before session validation
  (`daemon/middleware/auth.py:328-335`); `anonymous_view_paths` default `()`
  (`daemon/config.py:2997-2999`); the origin gate / veto model
  (`daemon/routers/live_views.py:1378`); the trusted-host builder
  (`:1095`); the declared-base anchor seam (`:969`); the forwarded-value
  extractor (`:1056`); the host-key normalization (`:1021`); the
  peer-gated loopback carve (`:1039`); rightmost-XFF keying (`:852`);
  secure-context page (`:834`); Accept-aware uniform 404 (`:567`) and the
  origin-gate 403 responder (`:603`).
