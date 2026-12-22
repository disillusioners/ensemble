# Live-Views Subsystem — Phase 1 + Phase 2 Runbook

- **Version:** 2.0 @ feature/live-views-url-and-rendering (Phase 1 + Phase 2 of the live-view subsystem commission, ships with the post-v0.18.1 release vehicle).
- **Canonical path:** `docs/runbooks/live-views.md` (matches the `docs/runbooks/` house convention; the other live-views planning lives in `.agents/shared/planning/live-views/`).
- **Scope:** the `GET/HEAD /views/<root>/<rel>` HTTP route family + the `GET/HEAD/POST /views/public/<root>/<rel>` public passcode lane + the `view_link` agent tool + the per-app `LiveViewsService` registry + the per-app `ViewPasscodeService` (Fernet-encrypted passcode substrate; P2 of live-view-passcode, 2026-10-17). **No write / delete / list endpoints** on the direct lane — read-only by design. **No auth at the daemon** for the direct lane — the edge guard is the deployment's responsibility. The public lane is gated daemon-side by the passcode + grant-cookie check (the canonical gate; the fronting proxy passes the prefix through — see the **§9 Public passcode lane** section below for the two-state exemption mechanism).

## 0. The single edge rule

**`/views/*` is public-by-obscurity and MUST sit behind the same OAuth proxy that fronts the daemon.** The daemon has no auth layer; the URL is the only access control. Three lines in the OAuth proxy (Caddy / nginx / Cloudflare Access) are sufficient:

```nginx
# Example (nginx) — adapt for your proxy of choice.
location /views/ {
    proxy_set_header Host $host;             # critical — HostCaptureMiddleware
                                            # reads this; do not overwrite
                                            # with the upstream default
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_pass http://127.0.0.1:9797; # the daemon
}
```

The Host header is the canonical signal the daemon uses to mint fully-qualified `view_link` output (see §6 for the chain). **Do NOT overwrite the Host header in the proxy** — the daemon's Host-capture tier relies on the value the client actually used.

The URL is "public-by-obscurity" the same way `/api/tmp_images/<id>` already is — the convention lives in `.agents/shared/conventions.md`. **The difference**: tmp_images keys are 32-hex content-addressed ids (unguessable in practice). `view_link` URLs carry the file's repo-relative path (a deterministic name like `mockups/landing.html`), so an attacker who can guess the project + path shape can read the artifact. **This is by design — the URL is meant to be a stable reference an implement-brief can carry, not a secret.** Edge auth is the layer that keeps it scoped to the right team.

**Two placements for the SAME routes — know which one you are operating.**

- **Single-port (the default, and what the block above shows):** `/views/*` — private and public lanes together — is fronted by the OAuth proxy to the main daemon (`127.0.0.1:9797`). Nothing else to do.
- **The standalone public surface (ENSEMBLE-53, when the `public-surface` role is armed):** `/views/public/**` is served by a **separate process** (the same promoted binary, bound to `192.168.1.151:9850`) and the edge routes that prefix to **9850** instead of 9797. The prefix is **exactly** `PathPrefix /views/public` — nothing wider. `/views/livez` is **outside** the prefix, so the health probe is a **direct LAN probe of `http://192.168.1.151:9850/views/livez`**, never an edge-forwarded one. The private lane and the minting tools stay on the main. The role and the bind are set in the **environment (the unit), never in the shared `config.yaml`** — a yaml role/bind is IGNORED loudly. Full procedure: `docs/runbooks/live-views-standalone.md`; doctrine: `docs/guidelines/guideline-live-views-standalone.md`. **What the main does with `/views/public` once the role is armed (the 410 fence) is PHASE B and is not mounted yet — the main still serves the namespace in this release.**

**Do NOT enable `/views/*` without edge auth in any internet-facing deployment.** Local dev (no proxy, direct daemon access) is fine; the URL is harmless on a laptop.

## 1. v1 scope (delivered)

* **Route family:** `GET /views/<root>/<rel>` and `HEAD /views/<root>/<rel>`. No POST, no DELETE, no LIST. Unknown root / unknown path / traversal / extension-not-allowed / torn sidecar / subsystem-off all return a uniform `404 {"error": "view not found"}` envelope (no body that distinguishes the cases, nosniff on every response).
* **Three seed roots** (config-driven; operator may add or disable any via `live_views.roots` in `config.yaml` + restart):
  * `designer-artifact` — project-scoped (REWORK 2026-10-07, M2). URL shape: `/views/designer-artifact/<project_shortname>/<feature>/design/mockups/<file>`. The first path segment after the root is the project shortname (must be a registered `Project.shortnames` entry), exactly like `planning`. The canonical mockups subtree is the `<project_workdir>/.agents/shared/planning/<feature>/design/mockups/` template; the resolver enforces the `*/design/mockups/*` shape by construction (M3) so the URL cannot serve arbitrary planning files under the `designer-artifact` name.
  * `planning` — project-scoped. URL shape: `/views/planning/<project_shortname>/<rel>`. The first path segment after the root is the project shortname (must be a registered `Project.shortnames` entry). The root is the per-project `.agents/shared/planning/` subtree.
  * `tmp-images` — delegates to the per-app `TmpImageStore` substrate. MIME comes from the sidecar record (architect risk #7 — NEVER extension-guessed). 32-hex image id only.
* **`view_link` tool** — agent-facing URL minter. **RESTRICTED first-release visibility (REWORK 2026-10-07, M1, user refinement #1).** The `view-views` category is in `PRIVILEGED_TOOL_CATEGORIES` (empty-allow agents do NOT get the tool); the three commissioned users (ari, leader, designer) opt in via `tools.allow: ["view-views"]` in their meta.json. The tool name stays in `KNOWN_TOOL_NAMES` (inventory, not the gate). Returns fully-qualified URLs by default (auto-detected from the most recent inbound Host the daemon served); falls back to bind-evidence (`http://127.0.0.1:<port>/...`); falls back to path-relative only when nothing trustworthy resolves. Route stays general; extensibility is per-agent allow entries + per-root config.
* **Designer write-through** — the design artifacts table contract (`agents/designer/skills-template/design-strategy.md:71`) gains a `view_url` column populated via `view_link('designer-artifact', f"{shortname}/{<row.path>}")` (REWORK 2026-10-07, M2 — the first URL segment is the project shortname, the rest is the row's `path` value, e.g. `view_link('designer-artifact', "ens/feat/design/mockups/landing.html")`). The LLM writes the column; the tool is the surface.

**Out of v1 scope** (Phase 2 candidates, not in this slice):
* FE WebView rendering of served content
* Auth at the daemon (the edge proxy is the layer)
* Write / delete / list endpoints (read-only by design)

## 1b. v2 scope (Phase 2 — delivered with the URL/rendering commission)

* **Fully-qualified `view_link` URLs (Phase 2).** `view_link` now returns an HTTP URL a chat client can click — see §6 for the four-tier precedence and the Host-capture auto-detect mechanism. No agent / operator change to the URL minting call; the tool is a thin wrapper around `LiveViewsService.build_url`, which now consults the `BaseURLResolver` chain.
* **Content-aware rendering.** `/views/<root>/<rel>.md` serves an HTML viewer page (renderer + sanitizer via pinned CDN, CSP nonce, SRI integrity) instead of the Phase 1 raw `text/markdown` blob. Other content types are unchanged — see §7 for the per-type table.

## 2. Operator notes

### 2.1 Add a new root

```yaml
# config.yaml
live_views:
  enabled: true
  roots:
    designer-artifact:                  # existing — project_scoped (REWORK M2)
      type: project_scoped
      path: .agents/shared/planning
      enabled: true
    planning:                            # existing — left in place
      type: project_scoped
      path: .agents/shared/planning
      enabled: true
    tmp-images:                          # existing — left in place
      type: tmp_images
      enabled: true
    docs:                                # NEW — operator-supplied
      type: filesystem
      path: /var/ensemble/docs           # absolute path (filesystem roots require absolute)
      enabled: true
      allowed_extensions: [html, css, js, md, pdf, png, jpg, svg]
      description: "Operator-curated HTML docs served at /views/docs/<rel>"
```

Then **restart the daemon**. The registry is read once at lifespan start; there is no SIGHUP / hot-reload for the roots table. Per the `live_views.*` config precedent, every operator change is a restart-to-flip.

### 2.2 Disable a root

Set `enabled: false` in the same config block, then restart. The root is still listed in `view_link`'s error envelope (so an agent that guessed the name gets a clear "disabled" hint) but the route family returns the uniform 404 for any URL keyed on the disabled root.

### 2.3 Disable the whole subsystem

Set `live_views.enabled: false`, then restart. The router still mounts the route family, but every request returns the uniform 404 (the service-level guard). `view_link` returns `Error: live-views subsystem is disabled`.

### 2.4 Switch the URL base to fully-qualified

Set `live_views.external_base_url: https://ensemble.example.com`, then restart. `view_link` mints `https://ensemble.example.com/views/<root>/<rel>` instead of path-relative. **The OAuth proxy MUST resolve the same hostname** — a mismatch (minted URL points to host A, the proxy is on host B) yields a confusing 404-from-proxy and a useful-but-hard-to-debug log line.

**Two mint bases (since the 2026-12-20 base flip — ENSEMBLE-53 step 4).** The resolver carries TWO operator keys, and they mint two different URL families:

* `live_views.external_base_url` — the **public base**: the origin the **Public URL** (the passcode-bearing `/views/public/<root>/<rel>` link) is minted on. House value: `https://view.ensem.dev` (the shipped `config.yaml` default since the 2026-12-20 flip).
* `live_views.authenticated_base_url` — the **authenticated base** (optional): the origin the **Authenticated URL** (the direct behind-OAuth lane `/views/<root>/<rel>` — emitted by `board_link`, `view_link` and `view_write`; `view_qa_publish` emits NO such line) is minted on. House value: `https://www.ensem.dev`. When the key is **unset or malformed** it falls back to the public base (`external_base_url`) — absent ⇒ neutral, the authenticated line simply rides the public base. Env override: `ENSEMBLE_LIVE_VIEWS_AUTHENTICATED_BASE_URL`.

The two keys are independent mint bases, not a consistency pair — nothing requires them to agree and nothing compares them. The board's Authenticated line stays INFORMATIONAL: the direct board lane (`/views/board/…`) 404s by design on every base (`board` is a reserved root — there is no behind-OAuth variant of the board view).

**Default (unset) is the recommended setting when the daemon has a deterministic public hostname** — Host-capture (§6) auto-detects whichever hostname the client used to reach the daemon and mints against that. Operators that need a hard override (e.g. an external HTTPS terminator they don't fully control, or a share-by-link feature in the FE that needs a canonical URL regardless of which client mints it) opt into the explicit override.

**MANDATE for behind-proxy / internet-exposed deployments.** HTTP `Host` is not authenticated (see §6 trust model). Any anonymous internet client can send `Host: evil.example.com` and poison the recorder until the next legitimate request lands. **Pre-auth Host poisoning is a blocker in that topology** — the only mitigation is the operator override, which always wins (chain step 1). Set `live_views.external_base_url` with the canonical public hostname **and** HTTPS scheme before exposing the daemon. Dev / loopback deployments where the URL space is uninteresting to attackers are exempt (the path-relative / bind-derived mints are harmless when the URL is only opened on the operator's laptop).

### 2.5 Verify the subsystem is alive

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8079/views/livez
# 200 = subsystem enabled and wired
# 404 = subsystem disabled OR lifespan did not wire the service
```

The `/views/livez` route is gated by the same uniform-404 envelope as everything else; a `200` response is a positive signal, a `404` is ambiguous (it could be "disabled" or "not wired") — check the daemon log for the `[LiveViews] subsystem ready:` line in the latter case.

**In the standalone placement** the health route lives on the public process's own bind and answers a REDUCED body (five base keys, `roots` dropped) with real `503` states instead of a uniform 404:

```bash
curl -sS -i http://192.168.1.151:9850/views/livez   # direct LAN probe — the edge never forwards this path
# 200 serving · 503 disabled · 503 degraded · 503 stale-version · 503 db-unreachable · 200 with main_reachable:false
```

### 2.6 `required_rel_subpath` — the per-root subpath gate (M3)

`project_scoped` roots may declare a `required_rel_subpath` list to pin the URL's rel path to a specific sub-tree under the per-project `entry.path` directory. The gate is enforced at resolve time in `daemon/services/live_views.py:452-467` as a contiguous sliding-window match over the rel's `/`-separated parts. Three shapes are valid:

* `required_rel_subpath: []` (empty list — default) — the gate is **skipped**. The rel may name any path under the per-project `entry.path` tree. The seeded `planning` root uses this shape (it serves the whole `.agents/shared/planning/` subtree).
* `required_rel_subpath: [""]` (or any list containing an empty string) — **rejected at config load (M11 loud-fail-at-boot)**. The validator in `daemon/config.py:_validate_root_shape` refuses to start the daemon with a single actionable error (`required_rel_subpath contains an empty segment — the sliding-window gate can never match a real path segment, so the root would uniformly 404 every URL`), not a uniform-404 at request time — an empty element can never match a real path segment, and a misconfig that boots is operationally worse than one that refuses to boot. The resolver-level uniform-404 fallback (`daemon/services/live_views.py:452-467`) is now defense-in-depth behind the validator. Cure: correct the config (use a populated list like `["design", "mockups"]`) and restart.
* `required_rel_subpath: ["design", "mockups"]` (populated, non-empty) — the gate fires. The rel's `/`-separated parts must contain the configured sequence as a CONTIGUOUS subsequence. The seeded `designer-artifact` root uses this shape; examples:
  * `feat/design/mockups/landing.html` — passes (parts `design`+`mockups` are adjacent).
  * `feat/random.html` — uniform 404 (`design`+`mockups` not present).
  * `feat/Design/mockups/landing.html` — uniform 404 (case-sensitive; segment comparison is exact).
  * `feat/design/extra/mockups/landing.html` — uniform 404 (the required sequence must be CONTIGUOUS, not just present).

The gate exists to make a per-root URL namespace (`designer-artifact` ≠ `planning`) actually mean what it says: an operator cannot accidentally expose the parent planning tree under the `designer-artifact` name. A uniform 404 on a `project_scoped` root that LOOKS well-formed is the symptom; the config is the cure.

## 3. Troubleshooting

### 3.1 `/views/livez` returns 404 in dev

The lifespan did not wire the `LiveViewsService`. Two usual suspects:
* `live_views.enabled: false` in `config.yaml` — set to `true` and restart.
* An exception during service construction (typically a misconfigured root — bad path, missing project, etc.). The daemon log at `[LiveViews] subsystem ready:` carries the resolved state; absence of the line means construction never finished.

### 3.2 `view_link` returns `Error: live-views service not initialized`

The service was never wired into the manager. This should not happen in production (the lifespan always wires it). In tests, the `InstanceManager` constructor accepts `live_views_service=None` (a typed error envelope, not a crash). The fix in production is to confirm the lifespan path is being exercised; in tests, the test fixture should pass a real service.

### 3.3 A specific root returns 404 but the file is on disk

Likely causes, in order of frequency:
1. The root is `disabled: false` (operator disabled it).
2. The file's extension is not in the root's `allowed_extensions` (uniform 404 by design — see `daemon/services/live_views.py:603-609`).
3. The file is a symlink whose target escapes the resolved root (the containment check fires; uniform 404).
4. The file's path traverses a `..` segment (the shape check fires; uniform 404).
5. The file is larger than the 32 MiB soft cap (uniform 404; the cap protects against accidentally serving a multi-GB log). Non-media files over the cap now also emit a server-side WARNING log naming root/rel/size/cap. Media (video/audio) files use a separate cap `max_media_bytes` (default 2 GiB) and return 413 (not 404) when exceeded.
6. The root is `project_scoped` with a non-empty `required_rel_subpath` (M3 subpath gate) and the rel path does not contain the configured sequence as a contiguous subsequence. See §2.6 for the three valid shapes (`[]` = gate skipped, `[""]` = **boot-time ValidationError (M11 loud-fail-at-load)**, populated list = sliding-window segment gate). The `[""]` case is now caught by the M11 validator in `daemon/config.py:_validate_root_shape` at config load — the daemon refuses to start with a single actionable error (`required_rel_subpath contains an empty segment — the sliding-window gate can never match a real path segment, so the root would uniformly 404 every URL`), not a uniform-404 at request time. A misconfig that boots is operationally worse than one that refuses to boot, so M11 surfaces it at load with the field name and the reason. The resolver-level uniform-404 fallback (`daemon/services/live_views.py:452-467`) is now a defense-in-depth layer; the symptom it would produce (a `project_scoped` root with a `required_rel_subpath` returning 404 on EVERY URL, even the canonical example path) is only reachable if a non-M11 path sneaks a broken subpath past the validator. Cure: correct the config (use a populated list like `["design", "mockups"]` for the seeded `designer-artifact` shape) and restart.
7. The root is `designer-artifact` (REWORK 2026-10-07 M2: project-scoped) and the URL's project shortname is not a registered `Project.shortnames` entry (uniform 404; check the project's shortnames list). Or the rel path is not under `*/design/mockups/*` (M3: the resolver enforces the mockups subtree prefix; uniform 404).
8. The root is `planning` and the URL's project shortname is not a registered `Project.shortnames` entry (uniform 404; check the project's shortnames list).

### 3.4 A specific URL returns the wrong MIME

`/views/<root>/<rel>` uses an explicit extension→MIME map (see `daemon/services/live_views.py:97-119`). Anything not in the map returns `application/octet-stream`. The map is **closed** — the daemon never consults the host `mimetypes` registry (`/etc/mime.types`): a packager who maps an agent-authored extension to `text/html` would let the browser execute the result on the daemon origin. The safe default for any extension outside the closed map is `application/octet-stream` (the spec's allowed fallback). If a deployment needs a new MIME for a common artifact, add it to `_EXT_TO_MIME` and file a PR.

The exception is `/views/tmp-images/<id>` — that path uses the sidecar MIME (architect risk #7), not the extension. The blob is extensionless on disk; the sidecar is the only source of truth.

Media extensions (mp4, m4v, webm, mov, ogv, mkv, mp3, m4a, aac, ogg, oga, opus, wav, flac) are served via the Range-capable streamed lane: `Accept-Ranges: bytes`, 206 partial content, streamed in 64 KiB chunks (memory O(64 KiB)/request). Cache policy stays `private, max-age=60` plus FileResponse strong ETag/Last-Modified for revalidation.

### 3.5 `view_link` returns a path-relative URL when I expected fully-qualified

The chain in §6 takes precedence top-down. The most common reasons a fully-qualified URL was NOT minted:

1. `live_views.external_base_url` is set to a malformed value (`javascript:`, no `://`, with a path, with userinfo) — falls through to step 2. Cure: correct the config value.
2. The Host-capture recorder has never seen a request (the daemon was freshly restarted; the next request after restart becomes the recorded base). For dev: `curl -H 'Host: foo.example.com' http://127.0.0.1:8079/livez` then `view_link`.
3. The proxy is overwriting the Host header (`proxy_set_header Host $proxy_host` instead of `$host`) — the daemon sees the proxy's hostname, not the client's. Cure: pass the client's Host through.
4. The bind-host is `0.0.0.0` and the daemon has seen no requests yet — step 3 maps to `http://127.0.0.1:PORT` (not `http://0.0.0.0:PORT` — that would be a nonsense URL). If the daemon has been idle long enough that step 2 has not fired, step 3 produces `http://127.0.0.1:PORT/...`.
5. The **authenticated** line looks wrong while the public line is fine — `live_views.authenticated_base_url` is set to a malformed value (no `://`, with a path, with userinfo). The resolver emits a ONE-SHOT warning naming the key, then the Authenticated URL falls back to the public base (`external_base_url`); nothing is blocked and nothing is minted on the malformed value. Cure: correct the value or drop the key (absent ⇒ neutral ⇒ the authenticated line rides the public base). This is the same fall-through shape as item 1, applied to the second key — the public mint is unaffected either way.

### 3.5a `view_link` returns `http://...` despite an HTTPS-only deployment

A specific downgrade case worth singling out from §3.5:

* **Direct-HTTPS-without-proxy deployments** — TLS is terminated BEFORE the daemon (a load balancer, a sidecar, an in-cluster nginx), but the LB does NOT forward `X-Forwarded-Proto: https`. The recorder sees no header → defaults to http → step 2 falls through → step 3 (bind-derived) mints `http://<bind>:<port>/...`. The deployment is HTTPS at the edge, but the URL mint is plaintext. Cure: **set `live_views.external_base_url` with an `https://` value** (chain step 1 always wins). The warning that surfaces on this case is `[LiveViews] view_link minted http://... but the recorder previously captured X-Forwarded-Proto: https evidence` (one-shot per process per bind-tier downgrade) — that warning only fires after the daemon has actually seen an https request, so a daemon that has NEVER recorded an https request mints http silently on bind-derived and logs the bind-fallback warning instead.

### 3.6 `.md` URLs serve raw text instead of a rendered page

Two possibilities:

1. The root's `allowed_extensions` does NOT include `md`. The allowlist gate fires before the wrapper dispatch — uniform 404 (the MIME shape is hidden behind the gate). Cure: add `md` to the root's `allowed_extensions`.
2. The daemon was built BEFORE Phase 2 landed. Re-pull the worktree and rebuild. (Phase 2 is wired into the router, not a separate service — a stale binary just serves `text/markdown` like Phase 1.)

## 4. Security notes

* **Uniform 404.** Every miss is the same body, the same code, the same `X-Content-Type-Options: nosniff`. A probing client cannot distinguish "root missing" from "traversal rejected" from "path missing" — this is the model the architect set for `/api/tmp_images/<id>` and we mirror it.
* **Read-only.** No `POST` / `DELETE` / `LIST` endpoints. The FastAPI router exposes GET + HEAD only. A request with any other method on `/views/<root>/<rel>` returns `405 Method Not Allowed` (the FastAPI default) — uniform 404 is reserved for the URL-level miss case.
* **No content sniffing.** Content-Type comes from the explicit map (filesystem / project_scoped roots) or the sidecar record (tmp-images root). Never `mimetypes.guess_type` on the read bytes. Never the magic-byte sniff the image tools use.
* **Path-traversal guards.** Every `resolve_for_instance` call runs `is_well_formed_rel_path` (rejects `..`, control chars, leading `/`, backslash, percent-encoded forms after decode) and a `realpath`-based containment check against the resolved root. The `tmp-images` root applies the same `^[a-f0-9]{32}$` regex as `/api/tmp_images/<id>`.
* **No auth at the daemon.** Same shape as `/api/tmp_images/<id>` (`.agents/shared/conventions.md`). The edge proxy is the layer. The `/views/livez` operator probe is NOT a public status — it reveals the subsystem state to anyone who knows the URL; do not expose `/views/*` directly to the internet without edge auth.
* **Host-header spoofing (Phase 2).** The Host-capture tier in §6 accepts whatever the client sent (HTTP Host is not authenticated). An anonymous attacker on the same network can poison the minted URL base with a chosen hostname by sending a request with `Host: evil.example.com`. Impact = the daemon mints `view_link` URLs that look like they point to `evil.example.com` until the next recorder reset. Mitigation = the operator override (`external_base_url`) ALWAYS wins — set it whenever the deployment has a known public hostname; the chain never falls through to Host-capture when the override is set. The HostRecorder also syntactically validates the value (no userinfo / path / whitespace / oversize) — see `_is_valid_host_header` in `daemon/services/live_views.py` — so a malformed Host cannot produce a malformed URL.
* **Markdown wrapper security posture (Phase 2).** The `.md` wrapper (§7) loads `marked@12.0.2` + `dompurify@3.0.11` from `cdn.jsdelivr.net` with `integrity="sha384-..."` + `crossorigin="anonymous"` attrs. The page carries a strict CSP:
  - `script-src 'self' https://cdn.jsdelivr.net 'nonce-X'` (no `unsafe-inline`, no `unsafe-eval`).
  - `style-src 'self' 'nonce-X' 'unsafe-inline'` — note: the literal header reads `unsafe-inline`, but **under CSP3 with a nonce present, modern browsers IGNORE `'unsafe-inline'` for nonce-carrying directives**. The effective runtime posture is stricter than the literal header reads: the nonce is the strict mechanism, and the `unsafe-inline` token only widens the surface for directives that lack a nonce (none here). The `unsafe-inline` token is kept in the literal header for defense-in-depth against older browsers that don't honor the nonce-overrides-inline rule (CSP1 / CSP2-era user agents), and to document the trade-off — markdown-emitted raw HTML inline styles can survive DOMPurify when authors write `<style>` tags; the wrapper degrades gracefully when this attribute is removed.
  - `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`.
  The raw markdown is HTML-escaped before being embedded in the wrapper's `<article><pre>` element — the only consumer is the bootstrap script, which reads via `.textContent` (auto-decodes the entities) and runs `marked.parse` + `DOMPurify.sanitize` before any `innerHTML` write. CDN compromise → SRI fails → script does not load → page shows the raw `<pre>` fallback (graceful degradation). Bootstrap failure (JS off / CDN unreachable / parse error / marked / DOMPurify availability guards tripped) → catch block leaves the embedded `<pre>` visible — the page is never blank.

## 5. Cross-references

* `daemon/services/live_views.py` — the registry + resolver (single source of truth for path-traversal guards, content-type map, URL minting chain, markdown wrapper).
* `daemon/routers/live_views.py` — the HTTP route family. GET + HEAD only. Phase 2 dispatches `.md` to the wrapper; everything else serves native.
* `daemon/api.py` — the `HostCaptureMiddleware` (Phase 2) reads `app.state.host_recorder` from `scope["app"]` on every request and feeds the URL-resolver chain.
* `daemon/routers/tmp_images.py:130` — the same path-traversal regex the tmp-images root applies (defense in depth — the live-views service applies the same gate).
* `daemon/tools/image_tools.py:465-480` — the project-workdir resolution pattern the `designer-artifact` root mirrors.
* `daemon/tools/live_views.py` — the `view_link` tool factory.
* `agents/designer/skills-template/design-strategy.md:71` — the design artifacts table contract (now carries a `view_url` column).
* `.agents/shared/conventions.md` — the public-by-obscurity file-serving convention.
* `docs/runbooks/live-views-standalone.md` — the standalone public-surface placement (install / enable / flip / disable / rollback); `docs/guidelines/guideline-live-views-standalone.md` — its doctrine, including the env-only role/bind rule.

## 6. URL resolution chain (Phase 2)

The `BaseURLResolver` (in `daemon/services/live_views.py`) is the single source of truth for the URL base. Precedence (top wins):

1. **Operator override** — `config.live_views.external_base_url`. The existing knob from Phase 1; always wins when set. The resolver syntactically validates the value (scheme + host + optional port, no path / userinfo / whitespace) — a malformed override falls through to step 2 rather than producing a bad mint.
2. **Host-capture auto-detect** — the most recent inbound HTTP request the daemon served. A small middleware (`HostCaptureMiddleware` in `daemon/api.py`) reads the `Host` header + `X-Forwarded-Proto` on every request and writes them to `app.state.host_recorder` (a tiny thread-safe state object). The resolver reads the latest record and mints `http(s)://<host>[:<port>]/views/<root>/<rel>`. Syntactic validation lives in `HostRecorder.record` — empty / malformed / userinfo / path-bearing / header-smuggling values are silently dropped (the middleware errors never break the request path).
3. **Bind evidence** — `config.daemon.host` + `config.daemon.port`. Wildcards (`0.0.0.0`, `::`, empty) collapse to `127.0.0.1` so the daemon never produces a nonsense URL like `http://0.0.0.0:8079/...`. Scheme `http`. This is the last-known-reachable guess — the tier that fires for single-host localhost dev and for behind-proxy deployments where the proxy doesn't forward Host and we haven't yet seen a host.
4. **None (path-relative fallback)** — `view_link` emits `/views/<root>/<rel>`. Last resort; should become rare after Host-capture kicks in (a daemon that has served even one HTTP request has a recorded host).

**Two bases, one trust anchor (since the 2026-12-20 base flip — ENSEMBLE-53 step 4).** The direct lane's mint may carry its OWN operator base (`live_views.authenticated_base_url`, falling back to the public base when unset/malformed — §2.4) — but the SECURITY reads key on the PUBLIC declaration only: the CSRF audience, the public pages' CSP origins and the views origin gate anchor on `external_base_url` plus the operator audience (`auth.allowed_origins` + `auth.external_redirect_base` + the one-shot auth copy). `authenticated_base_url` never widens the anchor set, and moving it never moves a trust boundary — it only changes the hostname printed in the direct lane's `view_link`-family output.

**Trust model.** Step 2 accepts whatever the client sent — HTTP Host is not authenticated. The risk is that an anonymous client can poison the minted URL base with a chosen hostname by sending a request with `Host: evil.example.com`. Mitigation:

- The operator override (step 1) ALWAYS wins. Set `external_base_url` whenever the deployment has a known public hostname; the chain never falls through to Host-capture.
- The HostRecorder syntactically validates the value (no userinfo / path / whitespace / oversize / header-smuggling). A malformed Host cannot produce a malformed URL.
- The recorder uses last-write-wins. The next request after any client mint becomes the new base — a polling client (like the FE's queue-status badge) stabilizes the base after one cycle.

**Why no localhost / private-IP blacklist.** An operator who runs the daemon behind a localhost-only reverse proxy still wants a localhost URL in their chat client. Blacklisting would force them to either set the operator override (loses Host-capture for legit dev loops) or set the daemon's bind host to a routable one (security regression). The trust model is documented above; the user controls when step 1 wins.

**X-Forwarded-Proto.** The middleware reads this header on every request and feeds the recorder; `https`, `HTTPS` (case-insensitive) mint `https://...`, anything else falls back to `http`. The header is set by the OAuth proxy / TLS terminator in front of the daemon. Direct-connect (no proxy) leaves it unset → `http://...`.

**Multi-hop X-Forwarded-Proto chains (RFC 7239 §7.5 first-hop rule).** RFC 7239 §7.5 mandates that proxies APPEND to the chain, not overwrite — a request that traversed `[client] → [edge-LB] → [internal-LB] → [daemon]` arrives at the daemon as `X-Forwarded-Proto: https, http, https` (leftmost = closest to the client). The resolver takes the **first comma-separated token** (`https` in this example) because that is the scheme the client actually used to reach the trust boundary; later hops' schemes reflect the inter-proxy transport, not the client-facing transport. **Multi-hop operators should expect the value nearest the client's first proxy hop to win** — if your edge LB normalizes the chain to a single value (or you have a single-proxy topology), the resolver's behavior matches the operator's mental model. If your proxies APPEND naively, configure the edge LB to overwrite (`proxy_set_header X-Forwarded-Proto $scheme`) or set `live_views.external_base_url` to make the choice deterministic and operator-controlled.

## 7. Content-aware rendering (Phase 2)

The router dispatches per-type on the resolved MIME:

| Extension | MIME (from `_EXT_TO_MIME`) | Render shape | Notes |
|-----------|----------------------------|--------------|-------|
| `.md` / `.markdown` | `text/markdown; charset=utf-8` | **HTML wrapper page** | Phase 2 — see §4 (security posture) + wrapper shape below |
| `.html` / `.htm` | `text/html; charset=utf-8` | Native (no wrapper, no CSP) | Designer mockups may carry legitimate `<script>` — over-restrictive CSP would break them |
| `.svg` | `image/svg+xml; charset=utf-8` | Native | nosniff header prevents SVG-with-script from being sniffed to executable |
| `.jpg` / `.jpeg` / `.png` / `.gif` / `.webp` | `image/*` | Native | Tmp-images: sidecar MIME (architect risk #7), never extension-guessed |
| `.pdf` | `application/pdf` | Native | Browser-native viewer |
| `.css` | `text/css; charset=utf-8` | Native | nosniff prevents sniffing to HTML |
| `.js` / `.mjs` | `application/javascript; charset=utf-8` | Native | Only executes if a parent page references them — no inline-script execution surface |
| `.txt` / `.json` / `.csv` / `.log` / `.yml` / `.yaml` / `.xml` / `.asc` / `.mmd` | `text/plain` / `application/json` / `application/yaml` / `application/xml` / `text/plain` | Native (text/* served as-is) | Browser displays monospace by default; a wrapper adds bytes without value |
| (anything else) | `application/octet-stream` | Native | Spec's safe "I don't know" answer — never sniff content |

**`.md` wrapper shape.** The HTML viewer page renders via:

- `marked@12.0.2` (`https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js`, sha384 SRI) — markdown → HTML.
- `dompurify@3.0.11` (`https://cdn.jsdelivr.net/npm/dompurify@3.0.11/dist/purify.min.js`, sha384 SRI) — XSS sanitizer.
- A per-request bootstrap reads the raw markdown (HTML-escaped in `<article id="rendered"><pre>`), runs `marked.parse` + `DOMPurify.sanitize`, and replaces `innerHTML`. On any failure (JS off, CDN unreachable, marked/DOMPurify missing), the bootstrap's catch block leaves the embedded `<pre>` visible — the page is never blank.
- A per-request CSP nonce (`secrets.token_urlsafe(16)`) gates the inline bootstrap script. No `unsafe-inline` for scripts.

**Why not server-side markdown rendering + sanitization (Phase 2 design choice).** The CDN client-side approach was chosen over a server-side Python implementation for three reasons:

1. **Zero new Python deps.** The current live-views subsystem has zero non-stdlib imports in `daemon/services/live_views.py`; a server-side implementation would need either a full markdown library (`markdown` / `mistune` / `mdformat` — none are small) AND a sanitizer (`bleach` / `nh3` — both add to install footprint) — both are heavyweight for what is fundamentally a viewer page.
2. **Browser sandbox.** The CSP + SRI + nonce stack is the defense in depth — a compromised CDN cannot inject new JS without the SRI failing, and the CSP further restricts the allowed script origin to `cdn.jsdelivr.net`. Server-side rendering shifts the trust boundary to the Python process (a vulnerability in a Python markdown lib is in the daemon process, not a sandboxed browser tab).
3. **Graceful degradation is a feature.** When the CDN is unreachable (proxy blocking, dev box being offline), the page shows the raw markdown in a readable `<pre>` rather than a 500. Server-side rendering would either succeed (the markdown lib is local) but lose the defense-in-depth cleanup, or fail (if the sanitizer rejects the input) and serve nothing.

The trade-off is documented: the wrapper depends on a single CDN (`cdn.jsdelivr.net`). The browser caches the scripts (HTTP semantics; both have a default immutable-style cache); the second visit loads the CDN scripts from the cache. For air-gapped deployments, an operator can run a local CDN mirror and override the URLs via a future config knob (deferred — the URL constants live in `daemon/services/live_views.py` and are greppable).

## 9. Public passcode lane (P2 of live-view-passcode, 2026-10-17)

> **Pointer runbook only.** The full deployment note (State-A HTTPRoute diff + ceremony + State-B code-seeded prefix-tag mechanism + the canonical-gate contract across the two-state migration) is `docs/runbooks/live-view-passcode-deployment.md` (P3 deliverable); the architecture-recommendation is at `.agents/shared/planning/live-view-passcode/architecture-recommendation.md`. This section is the summary a daemon operator needs to recognize the lane + verify the gate + recover from a misconfig.

### 9.1 What it is

A second URL family `GET/HEAD/POST /views/public/<root>/<rel>` that serves the SAME artifact bytes as the direct lane, gated daemon-side by a per-view **6-character passcode** (Fernet-encrypted at rest, case-insensitive on entry, alphabet `23456789abcdefghjkmnpqrstuvwxyz` — 31 symbols, 31⁶ ≈ 29.7 bits of entropy) + a **durable 10-strike lock** (counter on the row, persist-until-regenerate, `view_link(refresh=True)` is the only recovery) + a **per-IP token-bucket rate limit** ahead of the strike counter (default 5 / 5-per-minute, operator-tunable via `ENSEMBLE_LIVE_VIEWS_VERIFY_RATE_LIMIT_*` env knobs) + a **stateless Fernet grant cookie** (`view_grant`, `Path` = the EXACT public view URL, `HttpOnly; Secure; SameSite=Lax; Max-Age=86400`) issued on successful verify and consumed by the gate on subsequent GETs. The form action is the same URL (same-URL POST — `ADR D6:78`); the customer enters the code on a zero-JS interstitial (CSP `default-src 'none'; script-src 'none'` + nosniff + no-store + no-referrer).

The lane is the canonical gate in BOTH deployment states (architecture-recommendation.md §📌 DEPLOYMENT NOTE):

* **State A (oauth2-proxy front door):** the operator adds ONE `PathPrefix /views/public` HTTPRoute rule ordered BEFORE the catch-all in `infrastructure/k8s/ensemble/httproute.yaml`, pointing at the existing `ensemble-live:9797` Service — **or, in the standalone placement, at `192.168.1.151:9850`** (the public surface's own process; see §0). The proxy is a pure passthrough for that prefix; oauth2-proxy never sees the passcode flow.
* **State B (in-house OAuth2 module, oauth2-proxy retired):** the daemon-side `AuthMiddleware` keeps `/views/public/*` exempt via the **code-seeded PUBLIC prefix tag** — `tag_routes_by_path(app, path_prefix="/views/public")` is called at the `daemon/api.py` create_app registration site AFTER `include_router`. `auth.anonymous_view_paths` ships EMPTY and stays empty (the operator-knob path was REJECTED — `ADR D3:43-50`). No operator action required; no proxy coupling to unwind.

The canonical gate is daemon-side in BOTH states. Proxies are pure passthrough. **In the standalone placement the gate runs in the PUBLIC PROCESS, not the main**: the passcode tables are the same DB rows, and the standalone registers no auth middleware at all (there is nothing to exempt — the public lane is the whole app). The gate's behavior is identical; only the process changed.

### 9.2 Operator smoke

```bash
# (a) the public lane is reachable without auth on the canonical host
curl -i -o /dev/null -w '%{http_code}\n' https://ensemble.example.com/views/public/planning/ens/feat/plan.md
# 200 = interstitial (no row minted yet — uniform 404 if the operator wants to refuse the probe)
# 404 = not configured / no row minted / wrong host (the canonical-gate posture is fail-closed)

# (b) the public asset alias works without a grant cookie
curl -i -o /dev/null -w '%{http_code}\n' https://ensemble.example.com/views/public/assets/mermaid/mermaid.min.js
# 200 = vendored bundle served gate-free (asset-header lockdown; ADR D11:130)

# (c) the prefix tag exempts the lane from the in-house OAuth2 module (State-B only)
#     verified by the auth middleware unit test (T2 — `tests/integration/test_auth_middleware_dispatch.py`
#     extensions are P4's lane; for P2 the manager-side regression cage at `daemon/auth/route_meta.py:118-125`
#     pins the over-broad exclusion — `T3` pin).
```

### 9.3 The five fields `view_link` returns

P2 of `view_link` (architecture-recommendation.md D10):

* **Public URL** — `/views/public/<root>/<rel>` (fully qualified when `live_views.external_base_url` is set). The URL the customer opens.
* **Passcode** — the 6-character code (FROZEN alphabet; ALWAYS returned on every mint, including locked — the owner must see why `refresh=True` is needed).
* **Authenticated URL** — the legacy `/views/<root>/<rel>` shape. Preserved for behind-OAuth consumers; since the 2026-12-20 base flip it mints on `live_views.authenticated_base_url` when that key is set (else it rides the public base `external_base_url` — absent ⇒ neutral fallback). **Measured scope note (2026-12-20, HEAD-only):** the public name `view.ensem.dev` forwards ONLY `PathPrefix /views/public` → `ensemble-views:9850`; the direct lane (`/views/<root>/<path>`, `/views/livez`, `/api/*`) is **404 there**. A direct-lane URL minted on the public base resolves nowhere — the authenticated base (`https://www.ensem.dev` in the house config) is the lane's resolvable origin, so use the authenticated base for that lane.
* **Generation** — the passcode row's generation counter; `refresh=True` bumps this and silently revokes ALL outstanding grant cookies.
* **Locked** — `yes` iff the row is currently locked (10+ wrong verify attempts). The only recovery is `view_link(refresh=True)`.

### 9.4 Reserved-root guard

`public` is a **reserved root name** (architecture-recommendation.md D1:27 — three-layer guard: registry validator + service-side mirror + route-side mirror). A configured root literally named `public` refuses to boot with a clear actionable error pointing at the operator config. The router further collapses any `/views/<...>/{...}` request whose first segment is `public` to uniform 404, so a future config drift cannot route a public-lane URL through the direct lane.

### 9.5 Migration / rotation coupling

`SYSTEM_ENCRYPTION_KEY` rotation MUST re-encrypt `live_view_passcodes.wrapped_passcode` (the canonical rotation-coupling note — `.agents/shared/planning/agent-secrets/` + `daemon/services/view_passcode_service.py:52-78` docstring). A rotation that omits the live-view walk surfaces as `ViewPasscodeRotationRequired` on the next verify attempt; the customer sees the interstitial's generic error (NEVER a 500), and the owner must call `view_link(refresh=True)` to regenerate the passcode (which also silently revokes all outstanding grant cookies — the cookie invalidation is automatic on the next mint via the generation bump).

### 9.6 Knobs (operator `config.yaml` / env)

| Knob | Env var | Default | Meaning |
|------|---------|---------|---------|
| `verify_rate_limit_capacity` | `ENSEMBLE_LIVE_VIEWS_VERIFY_RATE_LIMIT_CAPACITY` | `5` | Per-IP token-bucket burst |
| `verify_rate_limit_refill_per_minute` | `ENSEMBLE_LIVE_VIEWS_VERIFY_RATE_LIMIT_REFILL_PER_MINUTE` | `5` | Per-IP token-bucket refill |
| `passcode_lockout_threshold` | `ENSEMBLE_LIVE_VIEWS_PASSCODE_LOCKOUT_THRESHOLD` | `10` | Consecutive wrong verifies → locked (today's P1 value is hard-coded; this knob wires the env path; P3 may consult) |
| `passcode_grant_ttl_seconds` | `ENSEMBLE_LIVE_VIEWS_PASSCODE_GRANT_TTL_SECONDS` | `86400` | Grant cookie lifetime (~24h, matches oauth2-proxy's `--cookie-expire=24h` house precedent) |
| `max_media_bytes` | `ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES` | `2147483648` (2 GiB) | Size cap for media (video/audio) files served via the Range-capable streamed lane; over-cap returns 413. Precedence env > yaml > default. |

### 9.7 What's NOT in this runbook (out of scope for P2)

- **State-A HTTPRoute exact YAML diff, ceremony (merge → apply → drill), rollback, XFF + Host-preservation pins** — `docs/runbooks/live-view-passcode-deployment.md` §1 (canonical operator runbook; the manifest implementation lives in the data-center-scripts repo as a separate lane, commit `e1980058`).
- **Drills** (two-state migration, State-B dry-run, ceremony checklist) — `docs/runbooks/live-view-passcode-deployment.md` §3 (transcripts archived under `.agents/shared/planning/live-view-passcode/evidence/`).
- **Security-review pack** (threat model + governor sign-off) — `.agents/shared/planning/live-view-passcode/phase4-plan.md` deliverable (P4).
- **Deployment-note doc** (operator-facing — the migration script + decision points) — **DELIVERED (P3): `docs/runbooks/live-view-passcode-deployment.md`.**

See `.agents/shared/planning/live-view-passcode/architecture-recommendation.md` §📌 DEPLOYMENT NOTE for the exact contract that must hold across the two-state migration.

## 10. Interactive Q&A views — renderer (default flip 2026-12-20)

- Publish-time renderer default is the Angular SHELL: omitting `renderer` at publish yields a shell page.
- `renderer="template"` is a typed refusal (`renderer_retired`) for NEW publishes.
- Existing template-published views keep serving byte-for-byte: the serve-side marker discriminator in `daemon/routers/live_views.py` `_interactive_page_response` is unchanged. Their deletion/conversion is a tracked follow-up (plan §7.3 step 5; rulings R1–R4), NOT done here.
  - **S2 EXECUTED 2026-12-21 (qa-more-detail-shell-default):** no longer byte-for-byte and no longer a follow-up. The template renderer is DELETED; a legacy (template-era) view now CONVERTS LAZILY on its first public read: the daemon anchored-parses the stored bytes for `const VIEW_ID = "…"; const TOKEN = "…";`, looks the view up BY ID, checks the path matches, and verifies the extracted token against that row's stored sha256 hash (constant-time compare). ONLY if it verifies is the token baked into the current shell. NO mint, NO rotation. The view id, the passcode row/generation and the grant cookies are untouched, so a held link keeps working and no answer is lost. Every other outcome serves HTTP 200 with the typed notice `legacy_view_unconvertible` (log-only reasons: `parse_miss`, `parse_ambiguous`, `view_missing`, `path_mismatch`, `verify_failed`, `shell_template_missing`, `get_view_failed`, `conversion_disabled`) — never a 500, never raw template bytes on the public lane. The 3 shell views published before S2 gain the boot guard + views origin at serve time (the page is ALWAYS re-rendered from the current shipped template; no re-publish needed).
- The shell page's app script is served ONLY by the standalone public surface (views origin). On an origin where `/views/public/qa-app/entry.js` is 404 the page cannot boot (today); share views-origin URLs (live: https://view.ensem.dev).
- Rollback = RELEASE rollback (deploy the previous release). A code-only rollback must change TWO things together — `RENDERER_SELECTOR_DEFAULT` back to `'template'` AND remove/gate the `renderer_retired` guard in `daemon/tools/live_view_qa.py` (`view_qa_publish`) — because the guard refuses `'template'` regardless of whether the value was passed explicitly or arrived through the default; flipping only the default makes every omitted-renderer publish hit the refusal (publish dead). No schema change either way (D6=0).
  - ⚠️ **RE-RULED by S2 (2026-12-21): the "No schema change either way (D6=0)" tail no longer holds** — S2 adds 3 ADDITIVE NULLABLE columns on the interactive-views table (`renderer`, `conversion_pending_since`, `converted_at`; rollback-safe: an old binary ignores them). And a code-only rollback is NO LONGER a selector flip: it must restore the template renderer + `_interactive_csp_value` + the template serve branch, so **keep the S2 revert as ONE commit**. Rollback = RELEASE rollback remains the primary path.
  - **Operator kill switch (S2):** `services.legacy_qa_template_conversion_enabled` (env `SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED` — `ServicesConfig` applies the `SERVICES_` prefix) — default ON; precedence DB override > env var > yaml literal > registry default. OFF ⇒ every stored-template view on the public lane serves the typed notice with reason `conversion_disabled` (never raw template bytes, never a crash). F1/F1′ shell pages are unaffected. Who may flip it: via the `settings` TOOL ⇒ ari + leader only; via REST ⇒ an operator session holding `settings:write`. **`requires_restart` is a REPORTED flag, NOT enforcement** — the PUT persists the DB override immediately, while the running seam keeps the boot value until the daemon restarts (`applies_at: "next daemon restart"`).
  - **Rotate refusals (S2):** a legacy view that has not been converted cannot be rotated — `legacy_view_rotation_frozen`, `rotation_deferred_in_flight` (quotes the pending-since timestamp), `rotation_target_unreadable`. A refused rotate leaves the on-disk bytes byte-identical and the token hash unchanged. Recovery: open the view once on the views origin (the ≥24 h idle gate must pass), then rotate.
  - **Views-origin resolution (how the fallback link is decided):** `declared_external_base_url` is a `@property` on `LiveViewsService` (the resolver is tier-1 operator declaration only, never request-derived). `_resolve_service(request)` may return `None` ⇒ the origin resolves to `""`. The client-side rule then treats `""` as NO LINK (message-only): the link renders iff the resolved origin is non-empty AND ≠ the current page origin AND the path is under `/views/public/`. The shipped `config.yaml` DOES set `external_base_url: https://view.ensem.dev`, but the RESOLVED origin at runtime may differ from the file, and the path/origin conditions may not hold — so the page may legitimately show the message without a link.
  - **Direct lane (pre-existing, out of scope):** `GET /views/{root}/{rel}` (behind the OAuth proxy) still serves the stored bytes RAW — no `script-src`, no passcode gate, the nonce placeholder unsubstituted. Known-accepted; optional follow-up is to route it through the same seam.
- Cross-ref: `.agents/shared/planning/qna-angular-spa/` (plan §7.3, decisions D5/D5a), `.agents/shared/planning/sonic-team/qa-more-detail-shell-default/HANDOFF.md`.
