# Phase 3 — Release Cut (slot re-derivation, bump, annotated tag at the bump, DETACHED stage — STAGE ONLY)

**Commission:** Ari Room + Working Tags (`ari-room-working-tags`) — Phase 3 of 3 (PLANNING ONLY).
**Plan set:** `.agents/shared/planning/ari-room/` — this file owns `G3.n` / `T3.n` / `R3.n`; phase-local risks carry a `Parent` column pointing at the program-level `R-AR-n` rows in `plan-overview.md` §7.
**Base tree:** worktree `/home/nea/ensemble-src-wt-ari-room-working-tags`, branch `feature/ari-room-working-tags`, base `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d` (lane tip == base at plan time; phases 1-2 land on this branch before this phase runs).
**Fence (verified, shared-meta KV `wt.claim.ari-room-working-tags`):** dev (`ensemble_dev`, `DAEMON_PORT=8079`), venv lazy (not created). Phase 3 runs NO tests — its commands are git + stage mechanics only. **Stage note (N9):** `stage.sh` provisions `.venv` via `uv run` and needs `uv` + Node on PATH (the `uv` resolution at `stage.sh:131-146` hard-refuses when both miss; `_build_frontend.sh` wraps `npm run build`); if the operator's session lacks them, fix the session PATH — never mutate `stage.sh`'s PATH.
**Artifact status:** PLANNING ONLY. Nothing below was executed at plan time. No commit, no tag, no push, no stage, no install-dir write. **STAGE ONLY — no live promote, no nonce, ever** (decisions.md hard constraint 7; `plan-overview.md` §2).

---

## 1. Objective

Carry the Phase-1 + Phase-2 work out of the tree and into a **ceremony-ready staged release** — and nothing else: re-derive the free version slot from the two slot populations (origin tags + staged release dirs), advance the integration tip, land the post-tip bump commit, cut the annotated tag AT THE BUMP, push by explicit refspecs only, and stage DETACHED at the tag with every freshness guard green and no override. The phase ends at `releases/<ver>/` + `manifest.json` + sidecars on the install dir with `pending_op` still `null`. The live promote is NOT performed here.

## 2. Scope

### In scope

- Version-slot re-derivation (tags + staged dirs; burned holes respected).
- Integration-tip advance and the post-tip bump commit (house 5-file bump set + CHANGELOG rename).
- Annotated tag AT THE BUMP commit; explicit-refspec pushes; NEVER `--tags` in either direction.
- DETACHED stage worktree at the tag; FE build via `scripts/upgrade/_build_frontend.sh`; `stage.sh live` with `ENSEMBLE_ROLLBACK_SAFE=1` explicit.
- Post-stage verification: L1/L2 freshness guards, 4-way sha256 identity, floor pair, `current` symlink, journal quietness.
- `rollback_safe` disclosure per D-AR-7.

### Out of scope

- **The live promote ceremony, the nonce, the 3-factor attestation, the `current` flip, the rollback decision** — the Emperor's/operator's ceremony; never this lane.
- Phase 1 prompt work and Phase 2 daemon work (referenced, never re-specified).
- Any floor-pair re-pin UNLESS the delta check (T3.1 step 5 / G3.6) proves a Phase-1/2 sibling touched `scripts/upgrade/**`, `daemon/plugin_subsystem/**`, `launcher.sh`, or `dev.sh` — this plan asserts they do not, and verifies rather than assumes.
- Any migration authoring (D-AR-7's file is authored by Phase 2; this phase only verifies it is IN the tagged tree).

---

## 3. House release POK — VERBATIM (the law this phase executes)

The three release rules below are quoted **character-for-character** from project operating knowledge. They are the binding order; the tasks in §5 implement them step by step.

> **(release-01)** Order: integration tip -> post-tip BUMP commit -> ANNOTATED tag AT THE BUMP (not the merge) -> push explicit refspecs, never --tags -> stage DETACHED at tag. Floor pair = integration-tip MERGE sha (see release-cut-02).

> **(release-02)** `git fetch --tags` exits 1: local v0.27.5/v0.29.6 diverge in object + peeled commit. --tags FETCH = origin->LOCAL; --tags PUSH = local->ORIGIN - run neither; tags only by explicit refspec. Truth = `git ls-remote --tags origin`.

> **(release-03)** Never re-cut a pushed tag; a pushed-but-never-staged tag CONSUMES its slot - take the free slot ABOVE it. Re-derive slots (tags + staged dirs) pre-cut; never take another lane's slot. Tag HOLES (v0.31.14, v0.31.57) are BURNED, not free.

Companion rule (release-cut-02, floor pair): "Floor pair must BOTH equal the step-1 MERGE commit SHA (not the bump SHA), in ONE bump commit: `PIPELINE_SCRIPTS_FLOOR_COMMIT` (daemon/tools/upgrade_tools.py:4145) + `PIPELINE_SCRIPTS_REV` (scripts/upgrade/lib.sh:95)." — The POK body's line anchors are stale against this worktree: the pair now lives at `scripts/upgrade/lib.sh:105` and `daemon/tools/upgrade_tools.py:4932`. The pair VALUES move with the tree (`fd4acbaf…` at the original plan read; `66a4a8b37…` in the `origin/latest` tree at the 06:15Z snapshot): they are READ LIVE at cut time (T3.1/T3.7) and asserted EQUAL (D6-8, `lib.sh:768`) — never hardcoded here. This lane asserts the pair needs NO re-pin from ITSELF (T3.1 merge-base delta + T3.2 lane-tip→merged-tip adjudication) because no sibling phase touches the executor-family paths; G3.6 verifies rather than assumes.

## 4. Verified mechanics (facts this phase is built on — all read in THIS worktree, 2026-12-03)

| # | Fact | Anchor |
|---|---|---|
| F1 | Version discipline: explicit `VERSION` required; plain token only; `git describe --tags --exact-match HEAD` must equal `VERSION` else exit 78 | `scripts/upgrade/stage.sh:196-208` |
| F2 | L1 tip-identity: staging tree HEAD must equal the integration tip (`origin/latest`, fallback `refs/heads/latest`); refusal class `non-tip-tree`; override argv-only `--allow-stale-stage` | `stage.sh:220` → `lib.sh:6099`; refusal taxonomy `lib.sh:5236-5240` |
| F3 | L2 provenance: binary + FE need a well-formed sidecar (`git_head == HEAD_SHA`, `git_dirty == false`, `artifact_sha256` match); sidecar written at build time (`_provenance_write`) | `stage.sh:284` (write), `:309` (binary verify), `:377` (FE verify); `lib.sh:5404` `_provenance_sidecar_ok` |
| F4 | FE presence: no `frontend/dist/frontend/browser` ⇒ refusal naming `bash scripts/upgrade/_build_frontend.sh` (bare `npm run build` yields NO sidecar ⇒ `provenance-missing`) | `stage.sh:348-354` |
| F5 | rollback_safe: unset + destructive-DDL grep (`DROP TABLE\|DROP COLUMN`) over `daemon/migrations/versions/*.sql` ⇒ exit 78; explicit env `1\|true` → `explicit=true`, `0\|false` → `explicit=false`; recorded in the release `manifest.json` | `stage.sh:394-420`; manifest write `stage.sh:1115` |
| F6 | Live lane guard: target `live` requires `ENSEMBLE_UPGRADE_LIVE=1` else exit 78 | `lib.sh:1463-1477` (`require_live_guard`), called `stage.sh:190` |
| F7 | Bump fileset: `pyproject.toml` + `daemon/__init__.py` + `tests/test_api.py` + `uv.lock`, plus `CHANGELOG.md` when the `[Unreleased]`→`[<ver>]` rename is staged (5-file house convention); targeted adds, never `git add -A`; commit message form `! New version <ver>` | `scripts/bump_version.py:81-160` |
| F8 | Bump residual: `subprocess.run(["uv", "sync"], check=True)` runs AFTER the file edits — a post-edit death leaves partial state | `scripts/bump_version.py:117` |
| F9 | Version in the `origin/latest` TREE (live snapshot, fetched at edit time) = `0.32.13` (both `pyproject.toml:3` and `daemon/__init__.py:3`); this lane's worktree still carries `0.32.10` until the T3.2 merge — the bump input and the next slot are derived live (T3.1/T3.3), never stated by this plan | `git show origin/latest:pyproject.toml`, `git show origin/latest:daemon/__init__.py` |
| F10 | Version evidence: boot banner `Starting Ensemble v{__version__}` | `daemon/__main__.py:847` |
| F11 | **SUPERSEDED (history only):** floor pair at the 06:15Z snapshot = `5fc86bebb` → `66a4a8b37dd1be6f60dc6d4fd2acc6e01945013d` (both sides equal in that tree). **Current snapshot (fetched at edit time):** pair = `102d3484bc5fd3ba2e9ccefa6b0aa305d72900d0` on BOTH sides (equal). The pair VALUES are read LIVE at cut time (T3.1/T3.7) and asserted EQUAL (G3.6, D6-8 at `lib.sh:768`) — this plan hardcodes NO sha. | `git show origin/latest:scripts/upgrade/lib.sh`, `git show origin/latest:daemon/tools/upgrade_tools.py`, equality refusal `lib.sh:768` |
| F12 | Highest origin tag at the fetched snapshot = `v0.32.13` — **CONSUMED** (tagged AND staged); tags read ONLY via `git ls-remote --tags origin` (never `git fetch --tags`); the next free slot is re-derived in T3.1 | `git ls-remote --tags origin` (fetched at edit time) |
| F13 | Staged release dirs at the fetched snapshot (unit = dirs; 7, sorted): `v0.31.44`, `v0.31.67`, `v0.32.10`, `v0.32.11`, `v0.32.12`, `v0.32.13`, `v0.32.5` — a SNAPSHOT, re-derived live in T3.1 | `ls -d /home/nea/agents-ensemble/releases/v*/` (fetched at edit time) |
| F14 | `current` → `$C0` (captured pre-cut in T3.1); `state.json` `current` = `$C0`, `pending_op` = `null`, `pending_restart` = `null` (nothing armed; no nonce minted) | `/home/nea/agents-ensemble/releases/state.json`, symlink `releases/current` (captured at cut start) |
| F15 | Tag holes `v0.31.14`, `v0.31.57` are BURNED, not free (release-03) | POK release-03 |
| F16 | Migration inventory: 144 `.sql` files at this worktree; the planned D-AR-7 file `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` does NOT exist yet (Phase 2 authors it) ⇒ 145 at cut | `ls daemon/migrations/versions/*.sql \| wc -l` |
| F17 | D-AR-7 delta: TWO additive nullable columns (`room_messages.tags`, `chatrooms.system_kind`) — UP adds two; DOWN drops the same two, SQLite-gated by `PRECONDITION: sqlite>=3.35.0`; PG mirrors both (`tags JSONB`, `system_kind TEXT`); ENSEMBLE_ROLLBACK_SAFE=1-eligible per D-AR-7 (live DOWN, additive-only) | decisions.md D-AR-7 (frozen) |
| F18 | Stage is operator-worktree-driven: stage worktree is DETACHED at the tag; payload ships `releases/<ver>/{agents,config.yaml,ensemble-prod,frontend,launcher.sh,manifest.json}`; payloads ship no `scripts/` | `stage.sh:10,50,1115`; self-upgrade blueprint |

## 5. Tasks (T3.1–T3.7 — exact ordered commands; NOT executed at plan time)

Commands are shown as they will be run at cut time. **`$V` is the ONLY version variable in this phase: T3.1 derives the free slot from live data and exports it; every later command (T3.2–T3.7) uses `$V`, and this plan hardcodes NO version literal.** Live snapshot (fetched at edit time): `origin/latest` = `07c766789` ("! New version 0.32.13"); tag `v0.32.13` EXISTS on origin and `releases/v0.32.13/` is staged ⇒ **`v0.32.13` is CONSUMED** and is never this lane's slot; the next free slot is re-derived in T3.1 and never trusted from this plan. (Prior snapshot 2026-12-03 06:15Z — origin/latest = `ce13f29bb`, v0.32.11 consumed, floor pair `66a4a8b37` — is SUPERSEDED and retained below as history.)

### T3.1 — Pre-cut census: slot re-derivation ($V) + tip + lane-contribution delta (release-03)

```bash
LOG="${LOG:-/tmp/ari-room-cut-$(date +%s)}"; mkdir -p "$LOG"
exec 2>"$LOG/g3_3_trace.log"    # C4: bind stderr (xtrace) BEFORE set -x, or the log is empty
set -x
cd /home/nea/ensemble-src-wt-ari-room-working-tags
C0="$(readlink /home/nea/agents-ensemble/releases/current)"   # pre-cut `current` symlink target
T0="$(date -u +%Y-%m-%dT%H:%M:%SZ)"                          # cut start (UTC) — journal-quietness window
export C0 T0
export LOG
echo "pre-cut current = $C0 ; cut start = $T0"
git status --porcelain                      # expect clean (or only .agents/ planning files, committed before cut)
git rev-parse HEAD                          # lane tip
git fetch origin latest && git rev-parse origin/latest   # NORMAL fetch of ONE refspec — never `git fetch --tags`
git ls-remote --tags origin | awk '{print $2}' | sed 's|refs/tags/||' | grep -v '\^{}' | sort -V | tail -5
ls -d /home/nea/agents-ensemble/releases/v*/ | xargs -n1 basename | sort -V
# Slot rule (release-03): V = the free slot ABOVE max(origin tags ∪ staged dirs), derived from LIVE data only.
# Holes v0.31.14 / v0.31.57 are BURNED — never reused. The 06:15Z snapshot's consumed tag is recorded in §5/F12 — it is never this lane's slot.
# House tags are plain vX.Y.Z (no prerelease suffixes), so the +1 is the last dotted component:
MAXTAG="$(git ls-remote --tags origin | awk '{print $2}' | sed 's|refs/tags/||' | grep -v '\^{}' | sort -V | tail -1)"
MAXDIR="$(ls -d /home/nea/agents-ensemble/releases/v*/ | xargs -n1 basename | sort -V | tail -1)"
V="v$(printf '%s\n' "$MAXTAG" "$MAXDIR" | sort -V | tail -1 | sed 's/^v//' | awk -F. '{$NF=$NF+1; print}' OFS=.)"
export V                                    # THE ONLY version literal in this phase — T3.2-T3.7 all use "$V"
TAGS_BASELINE="$(git ls-remote --tags origin | awk '{print $2}' | sed 's|refs/tags/||' | grep -v '\^{}' | sort)"
export TAGS_BASELINE
echo "tag baseline captured: $(printf '%s\n' "$TAGS_BASELINE" | wc -l) tags"
# N3: release-slot concurrency — a sibling lane may be mid-cut on the latest consumed tag (see F12); worktree ensemble-src-wt-stage-<consumed> may exist;
#     list in-flight cuts and FAIL if any claims $V; the stage worktree name is per-version and must be absent before creation
ls -d /home/nea/ensemble-src-wt-stage-* 2>/dev/null
[ -e "/home/nea/ensemble-src-wt-stage-${V}" ] && { echo "stage worktree for $V already exists — refuse"; exit 1; }
# Floor-pair delta anchored to the LANE CONTRIBUTION (B4): merge-base -> lane tip, NOT origin/latest (which moves):
BASE="$(git merge-base origin/latest HEAD)"
DELTA="$(git diff --name-only "$BASE" HEAD -- scripts/upgrade/ daemon/plugin_subsystem/ launcher.sh dev.sh daemon/tools/)"
[ -z "$DELTA" ] || { echo "delta non-empty: $DELTA"; exit 1; }
# expect EMPTY ⇒ this lane owes NO floor-pair re-pin; the pair itself is READ LIVE and asserted EQUAL in G3.6 (no hardcoded sha)
```

Depends on: Phase 1 + Phase 2 merged (T3.2 precondition). Acceptance: `$V` exported from live data; `$C0`/`$T0` captured; in-flight cuts listed and `$V` not among them; stage worktree for `$V` absent; delta list EMPTY; lane clean.

### T3.2 — Integration: advance the integration tip (release-01 step 1)

```bash
cd /home/nea/ensemble-src-wt-ari-room-working-tags
LANE_TIP="$(git rev-parse HEAD)"                 # lane tip BEFORE the merge (B4 post-merge re-check anchor)
git merge origin/latest          # sync-merge first: never land on a stale tip
# resolve Phase-1/2 work is ON this branch (or merged into it); tree clean after
git push origin feature/ari-room-working-tags:latest   # EXPLICIT refspec — advances integration tip M
M="$(git rev-parse HEAD)"        # record M = the integration-tip MERGE sha (floor-pair anchor if ever owed)
export M
# POST-merge floor re-check (B4): lane-tip -> merged-tip over the executor-family paths.
# Non-empty here means FOREIGN executor changes rode in on the merge — adjudicate against those lanes'
# own re-pins; THIS lane's innocence is proven by T3.1's empty pre-merge merge-base delta.
DELTA="$(git diff --name-only "$LANE_TIP" "$M" -- scripts/upgrade/ daemon/plugin_subsystem/ launcher.sh dev.sh daemon/tools/)"
[ -z "$DELTA" ] || { echo "delta non-empty: $DELTA"; exit 1; }
# Mid-flight slot re-assertion ($V from T3.1): another lane must not have taken the slot while we merged
git ls-remote --tags origin | grep -q "refs/tags/$V" && echo "SLOT $V TAKEN — STOP, re-run T3.1" || echo "slot $V still free"
```

Acceptance: `origin/latest == HEAD == M`; the push was a fast-forward (no force); post-merge executor delta adjudicated; slot `$V` confirmed still free.

### T3.3 — Post-tip BUMP commit B (release-01 step 2)

```bash
cd /home/nea/ensemble-src-wt-ari-room-working-tags
# stage the CHANGELOG rename BEFORE the bump script runs, so the 5-file convention commits together:
sed -i "s/^## \[Unreleased\]/## [$V]/" CHANGELOG.md
grep -q "^## \[$V\]" CHANGELOG.md || { echo "CHANGELOG row for $V missing"; exit 1; }
# A4: tie the bump to $V — pre-bump version captured from the merged base, then asserted against $V
BASE_VER="$(grep -E '^version = ' pyproject.toml | head -1 | sed 's/.*"\([^"]*\)".*/\1/')"   # version on the merged base (origin/latest), i.e. the immediately-preceding slot
PREV_VER="$(python3 -c "v='${V#v}'.split('.'); v[-1]=str(int(v[-1])-1); print('.'.join(v))")"   # the patch immediately below $V
[ "$BASE_VER" = "$PREV_VER" ] && echo "merged-base version $BASE_VER == patch immediately below $V (OK)" || { echo "merged-base version MISMATCH: $BASE_VER != $PREV_VER (R3.5)"; exit 1; }
echo "merged-base version = $BASE_VER ; target = ${V#v}"
uv run python scripts/bump_version.py patch     # bumps from the version origin/latest carries; updates pyproject.toml, daemon/__init__.py, tests/test_api.py, uv.lock; commits "! New version <new ver>"
# A4 post-bump assertions: both version-bearing files now carry EXACTLY ${V#v}
grep -qE "^version = \"${V#v}\"$" pyproject.toml && echo "pyproject.toml version == ${V#v}  (OK)" || { echo "pyproject.toml version MISMATCH (R3.5)"; exit 1; }
grep -qE "^__version__ = \"${V#v}\"$" daemon/__init__.py && echo "daemon/__init__.py __version__ == ${V#v}  (OK)" || { echo "daemon/__init__.py version MISMATCH (R3.5)"; exit 1; }
# NO amend is performed (N10): `bump_version.py`'s `! New version <ver>` message is the form of record; release-01 does not mandate a message form
git show --stat HEAD | head -12   # expect the 5-file set (or 4 + explicit CHANGELOG note), nothing else swept in
git status --porcelain            # expect clean — a dirty tree here is R3.5
B="$(git rev-parse HEAD)"         # record B = the post-tip BUMP commit (the tag target)
export B
```

Acceptance: B = child of M; exactly the house bump fileset; tree clean (F7/F8 residual covered by the `--stat` + status check).

### T3.4 — Annotated tag AT THE BUMP + explicit-refspec pushes (release-01 steps 3-4)

```bash
cd /home/nea/ensemble-src-wt-ari-room-working-tags
# E4: concurrent-push re-check — re-fetch and assert origin/latest still == M before tagging
git fetch origin latest && [ "$(git rev-parse origin/latest)" = "$M" ] || { echo "latest moved since T3.2 — STOP"; exit 1; }
git tag -a "$V" -m "$V - ari room + working tags; staged only, not promoted"   # AT B, unsigned, house msg form
git rev-parse "$V^{commit}"    # expect == B — an ANNOTATED tag's plain rev-parse returns the TAG OBJECT sha, NOT the commit; ^{commit} peels it (B3)
git rev-parse "$V^"            # expect == M (parent chain through B to the merge M)
git push origin HEAD:latest    # advance integration tip to B (L1 tip-identity needs HEAD == origin/latest at stage)
git push origin "refs/tags/$V"   # EXPLICIT tag refspec — never `git push --tags`
git ls-remote --tags origin | grep "$V"   # confirm the tag landed (truth source per release-02)
```

Acceptance: `"$V^{commit}"` == B (B3); `"$V^"` == M; both pushes explicit; NO `--tags` flag anywhere in the session.

### T3.5 — Stage prep: DETACHED worktree at the tag, clean builds (release-01 step 5)

```bash
# operator-created stage worktree (stage.sh has ZERO worktree tokens — the operator cuts it):
git -C /home/nea/ensemble-src-wt-ari-room-working-tags worktree add --detach "/home/nea/ensemble-src-wt-stage-${V}" "$V"
cd "/home/nea/ensemble-src-wt-stage-${V}"
git rev-parse HEAD             # expect == B; git describe --tags --exact-match HEAD == "$V"
rm -rf dist/ frontend/dist/    # stale-dist trap (R3.7): never stage a stale stub
( cd frontend && npm ci )      # A1: fresh stage worktree; deps are gitignored and absent — install before build
test -d frontend/node_modules  # A1 acceptance: node_modules existed BEFORE the build
bash scripts/upgrade/_build_frontend.sh   # the WRAPPER stamps the provenance sidecar; bare `npm run build` does NOT (F4)
ls frontend/dist/frontend/browser/index.html   # FE present
```

Acceptance: detached HEAD at the tag; FE built WITH sidecar.

### T3.6 — Stage: `stage.sh live`, rollback_safe explicit, NO overrides (release-01 step 5, completed)

```bash
cd "/home/nea/ensemble-src-wt-stage-${V}"
# N8: re-fetch the integration tip and assert the stage tree equals it (lib.sh:6119 _tip_sha prefers the remote-tracking ref)
git fetch origin latest
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/latest)" ] || { echo "stage tree != origin/latest — re-merge/re-push before staging"; exit 1; }
# A5/C2: refuse if the slot was taken between census and stage (stage.sh:1264-1285 silently replaces an existing releases/$V)
[ "$(git rev-parse "$V^{commit}")" = "$B" ] || { echo "TAG $V does not point at B — STOP"; exit 1; }
[ ! -e "/home/nea/agents-ensemble/releases/$V" ] || { echo "RELEASE DIR $V already exists — STOP"; exit 1; }
if ! grep -qx "$V" <<<"$TAGS_BASELINE" && [ "$(git rev-parse "$V^{commit}")" != "$B" ]; then echo "FOREIGN TAG $V — STOP, re-derive in T3.1"; exit 1; fi
# A5: re-derive and re-assert BOTH slot populations immediately before stage
MAXTAG="$(git ls-remote --tags origin | awk '{print $2}' | sed 's|refs/tags/||' | grep -v '\^{}' | sort -V | tail -1)"
MAXDIR="$(ls -d /home/nea/agents-ensemble/releases/v*/ | xargs -n1 basename | sort -V | tail -1)"
echo "re-derived: maxtag=$MAXTAG maxdir=$MAXDIR (must both be < $V)"
[ "$(printf '%s\n' "$MAXTAG" "$V" | sort -V | head -1)" = "$MAXTAG" ] && [ "$MAXTAG" != "$V" ] || { echo "MAXTAG not strictly < $V"; exit 1; }
[ "$(printf '%s\n' "$MAXDIR" "$V" | sort -V | head -1)" = "$MAXDIR" ] && [ "$MAXDIR" != "$V" ] || { echo "MAXDIR not strictly < $V"; exit 1; }
ENSEMBLE_UPGRADE_LIVE=1 VERSION="$V" ENSEMBLE_ROLLBACK_SAFE=1 bash scripts/upgrade/stage.sh live
# NO --skip-build (binary must be built from THIS tree so the sidecar stamps B's HEAD_SHA)
# NO --allow-stale-stage (L1 must pass on merit; an override would journal stage_freshness_override and fail G3.4)
ls "/home/nea/agents-ensemble/releases/$V/"
cat "/home/nea/agents-ensemble/releases/$V/manifest.json" | python3 -c "import json,sys; m=json.load(sys.stdin); print(m.get('version'), m.get('rollback_safe'))"
# N6: make the 4-way sha an ASSERTED equality (manifest == sidecar == dist binary == release-dir binary), not a print
sha256sum "/home/nea/ensemble-src-wt-stage-${V}/dist/ensemble-prod" "/home/nea/agents-ensemble/releases/$V/ensemble-prod" | sort -u | wc -l   # expect 1 (both files identical)
MANIFEST_SHA="$(python3 -c "import json;print(json.load(open('/home/nea/agents-ensemble/releases/$V/manifest.json'))['artifact_sha256'])")"
SIDECAR_SHA="$(python3 -c "import json;print(json.load(open('/home/nea/ensemble-src-wt-stage-${V}/dist/ensemble-prod.build-provenance.json'))['artifact_sha256'])")"
BINARY_SHA="$(sha256sum "/home/nea/agents-ensemble/releases/$V/ensemble-prod" | awk '{print $1}')"
[ "$MANIFEST_SHA" = "$SIDECAR_SHA" ] && [ "$SIDECAR_SHA" = "$BINARY_SHA" ] && echo "4-WAY SHA EQUALITY ASSERTED: $BINARY_SHA" || { echo "4-WAY SHA MISMATCH (R3.7)"; exit 1; }
```

Acceptance: stage completes exit 0; release dir populated; `rollback_safe: true` with source `explicit`; manifest/sidecar/binary shas agree (4-way identity checked in G3.5).

### T3.7 — Post-stage verification sweep (gates G3.4–G3.7 evidence collection)

```bash
cd "/home/nea/ensemble-src-wt-stage-${V}"
JOURNAL="${JOURNAL:-/home/nea/agents-ensemble/releases/state.json}"; export JOURNAL
git show "$V":daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql | grep -cE '^[[:space:]]*ALTER TABLE [^;]*ADD COLUMN tags'        # expect 1 (A3)
git show "$V":daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql | grep -cE '^[[:space:]]*ALTER TABLE [^;]*ADD COLUMN system_kind'  # expect 1 (A3)
git show "$V":daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql | grep -cE '^[[:space:]]*ALTER TABLE [^;]*DROP COLUMN'             # expect 2, uncommented (A3)
git show "$V":daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql | grep -cE '^[[:space:]]*--.*DROP COLUMN'                          # expect 0 (A3)
git show "$V":daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql | grep -cE '^[[:space:]]*CREATE TABLE'                             # expect 0 (A3)
git show "$V":daemon/manager.py | grep -cE 'ADD COLUMN IF NOT EXISTS tags JSONB'        # expect 1 (A3)
git show "$V":daemon/manager.py | grep -cE 'ADD COLUMN IF NOT EXISTS system_kind TEXT'  # expect 1 (A3)
git show "$V":scripts/upgrade/lib.sh | grep -n '^PIPELINE_SCRIPTS_REV='        # floor pair read LIVE from the tagged tree (G3.6 leg 1)
git show "$V":daemon/tools/upgrade_tools.py | grep -n 'PIPELINE_SCRIPTS_FLOOR_COMMIT ='   # floor pair read LIVE from the tagged tree (G3.6 leg 2)
python3 -c "import json; s=json.load(open('/home/nea/agents-ensemble/releases/state.json')); print('current',s['current']); print('pending_op',s['pending_op']); print('pending_restart',s['pending_restart'])"
ls -la /home/nea/agents-ensemble/releases/current    # symlink UNCHANGED from its pre-cut capture (== "$C0") (G3.7)
# post-cut journal quietness (C3): live state.json history rows carry {ts,event,detail} (NO 'action' key);
# fail if any row with event in the promote/flip/commit/rollback/halt family has ts > $T0
python3 - "$T0" <<'PY'
import json, sys
t0 = sys.argv[1]
s = json.load(open('/home/nea/agents-ensemble/releases/state.json'))
hist = s.get('history', [])
# key-union assertion: every history row uses exactly {ts, event, detail}
keys = {k for h in hist for k in h.keys()}
assert keys <= {'ts','event','detail'}, f"unexpected history keys: {keys - {'ts','event','detail'}}"
bad = [h for h in hist if h.get('event') in {'promote-start','intent_flip','flip_pending_verdict','commit','rollback','halt'} and (h.get('ts') or '') > t0]
assert not bad, f"post-cut promote/flip/commit/rollback/halt rows: {bad}"
print('journal quiet: no promote/flip/commit/rollback/halt rows after', t0, '; key union =', sorted(keys))
PY
# E3: trace-log greps (G3.3) — must run on a NON-EMPTY log
[ -s "$LOG/g3_3_trace.log" ] || { echo "xtrace log is EMPTY — exec-before-set-x did not bind"; exit 1; }
[ "$(grep -cE 'git +fetch[^|]*--tags' "$LOG/g3_3_trace.log")" -eq 0 ] || { echo "fetch --tags observed in trace"; exit 1; }
[ "$(grep -cE 'git +push[^|]*--tags' "$LOG/g3_3_trace.log")" -eq 0 ] || { echo "push --tags observed in trace"; exit 1; }
```

Acceptance: all four gate evidence sets collected green.

---

## 6. Gates (G3.1–G3.7 — each with its evidence)

| Gate | Assertion | Evidence (commands / artifacts) |
|---|---|---|
| G3.1 | Slot census (release-03): the cut slot is the free slot ABOVE max(origin tags ∪ staged dirs); holes `v0.31.14`/`v0.31.57` not reused; no other lane's slot taken | `git ls-remote --tags origin` output + `ls -d /home/nea/agents-ensemble/releases/v*/` output captured in T3.1; slot derivation written into the cut record |
| G3.2 | Commit-graph order (release-01): M (integration-tip merge) → B (post-tip bump, child of M) → T (annotated tag AT B); floor-pair anchor = M if ever owed. **Annotated-tag caveat (B3): a plain `rev-parse "$V"` returns the TAG OBJECT sha — the commit is reached via `$V^{commit}`** | `git rev-parse "$V^{commit}"` == B; `git rev-parse "$V^"` resolves through B to M; `git log --oneline -3 "$V"` shows bump commit directly under the tag |
| G3.3 | Tag hygiene (release-02): explicit refspecs only; `git ls-remote --tags origin` is the truth source; zero `fetch --tags` / `push --tags` invocations | `LOG="${LOG:-/tmp/ari-room-cut-$(date +%s)}"; mkdir -p "$LOG"`; `exec 2>"$LOG/g3_3_trace.log"` BEFORE `set -x` (so the xtrace lands in the log, not an empty file); `[ -s "$LOG/g3_3_trace.log" ]` (non-empty) before the grep; narrow the literal grep to the two patterns `git +fetch[^\|]*--tags` and `git +push[^\|]*--tags` (run separately) so `git describe --tags --exact-match` (stage.sh:196-208) cannot false-positive; session log + trace greps clean; the two pushes in T3.4 are `HEAD:latest` and `refs/tags/$V` |
| G3.4 | Stage freshness (F1-F3): exact-match tag gate green; L1 `HEAD == origin/latest` green; L2 sidecars green (`git_head == HEAD_SHA`, `git_dirty == false`, sha match); `STAGE_FRESHNESS_OVERRIDE` NOT used | `stage.sh` exit 0 without `--allow-stale-stage`; journal grep: `grep -c 'stage_freshness_override' "$JOURNAL"` == 0 (resolve the install journal path at T3.1); no `stage_freshness_override` row in the install journal (`state.json` history); refusal classes of record: `lib.sh:5236-5240` |
| G3.5 | Payload completeness: release dir carries agents/config/binary/frontend/launcher/manifest; 4-way sha256 identity (release dir == dist == manifest == sidecar) — ASSERTED equality: `manifest artifact_sha256 == sidecar sha256 == sha256sum(dist binary) == sha256sum(release-dir binary)` (or cite stage's own `integrity_verify` as the authority and drop the print-only leg); the D-AR-7 migration file `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` IS in the tagged tree with BOTH columns (`tags`, `system_kind`) present in its UP and its live DOWN; version banner pins `$V` (`daemon/__main__.py:847`) | T3.6/T3.7 sha + `git show` outputs; manifest `version` field == `$V` |
| G3.6 | Floor pair (release-01/release-cut-02): the LANE-CONTRIBUTION delta is EMPTY (T3.1 pre-merge `merge-base origin/latest HEAD` → lane tip; T3.2 post-merge lane-tip → merged-tip, foreign hunks adjudicated) ⇒ NO re-pin owed by this lane; the TWO LIVE-READ pair values (T3.7 `git show "$V":…`) EQUAL each other (D6-8, `lib.sh:768`) — **no sha is hardcoded anywhere in this plan** | T3.1 + T3.2 `git diff --name-only` outputs (EMPTY/adjudicated); T3.7 `git show "$V":scripts/upgrade/lib.sh` REV == `git show "$V":daemon/tools/upgrade_tools.py` FLOOR (string-equal, live) |
| G3.7 | No promote / no nonce / journal quiet: `pending_op == null`, `pending_restart == null`, `current` symlink unchanged from its pre-cut capture (`$C0`), no promote/flip/commit/rollback/halt history row with ts > `$T0`, history key union exactly {ts,event,detail}, no nonce ever minted by this lane | T3.7 `state.json` + symlink outputs; session log shows zero `promote.sh` invocations |

**Gate order:** G3.1 → (T3.2-T3.4) → G3.2 + G3.3 → (T3.5-T3.6) → G3.4 + G3.5 + G3.6 → (T3.7) → G3.7. A red gate STOPS the cut; a pushed tag consumed by a red stage still burns its slot (release-03) — re-derive and take the next slot above.

---

## 7. Rollback posture (per D-AR-7)

- **Delta:** TWO additive nullable columns — `room_messages.tags` and `chatrooms.system_kind`. UP: `ALTER TABLE room_messages ADD COLUMN tags JSON;` + `ALTER TABLE chatrooms ADD COLUMN system_kind TEXT;`. DOWN drops the SAME TWO, **live and uncommented**, gated by `PRECONDITION: sqlite>=3.35.0` in the migration header. PG mirrors for BOTH (`ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS tags JSONB`, `ALTER TABLE chatrooms ADD COLUMN IF NOT EXISTS system_kind TEXT`) in `_ensure_postgres_columns`, `manager.py:9399+`. No new table, no backfill, no data rewrite. Old message rows read as `tags IS NULL` = no channel membership (D-AR-4); old room rows read as `system_kind IS NULL` = ordinary user rooms the machinery never adopts (D-AR-1 conflict matrix: foreign-same-name → invisible, materialize beside).
- **`ENSEMBLE_ROLLBACK_SAFE=1` eligibility (D-AR-7, amended):** the two columns are `ENSEMBLE_ROLLBACK_SAFE=1`-eligible — nullable ADD COLUMN with a **LIVE DOWN on both** (the §10.4/AMD-AR-10 replacement for the formerly commented/inert DOWN; a passive rollback under `rollback_safe=1` would be a false disclosure). Two properties, stated separately: (i) **this lane's migration is clean** — 0 `DROP TABLE`, 2 live `DROP COLUMN` (both gated by `PRECONDITION: sqlite>=3.35.0`), additive-only, no data rewrite; (ii) **`stage.sh`'s destructive-DDL grep is full-history, not the delta gate** — it greps `DROP TABLE|DROP COLUMN` over ALL 119/144 pre-existing migrations and matches 119 of them; it is NOT a statement about this delta, and it is NOT the thing `rollback_safe=1` attests. The explicit=true choice is recorded in `manifest.json` (`ROLLBACK_SAFE_SRC="explicit=true"`, `stage.sh:394-420`) with THIS delta-scoped rationale: the destructive-DDL grep of record is full-history and matches PRE-EXISTING migrations, not this delta; **the DOWN drops the SAME TWO columns (live, gated by PRECONDITION: sqlite>=3.35.0), and a binary rollback leaves them inert until an explicit `rollback_migration`** (the DOWN runs only if an explicit `rollback_migration` is invoked, and only where the sqlite>=3.35.0 precondition holds). This is the D-AR-7 disclosure, applied at stage time via T3.6's env var.
- **What a rollback would mean:** the previous release's binary never reads or writes `tags` or `system_kind`; delivery is name-only (`tagged_members`), so zero behavioural surface is lost; working_tags in `instance_metadata` is migration-free and survives any binary swap.
- **Rollback consumers (N7):** `promote.sh:751-754` and `rollback.sh:240-242` read `manifest.rollback_safe`; the disclosure above is what they act on. The destructive-DDL full-history caveat stands: `stage.sh`'s grep is NOT the delta gate.

## 8. Risks (R3.1–R3.8, phase-local; Parent = program risk in `plan-overview.md` §7)

| # | Risk | Parent | Impact | Likelihood | Mitigation |
|---|---|---|---|---|---|
| R3.1 | Tag cut at the merge M instead of the bump B — violates release-01 and breaks the exact-match gate | R-AR-9 | High | Low | G3.2 asserts `git rev-parse "$V^{commit}"` == B (annotated-tag peel, B3); the tag is cut immediately after T3.3 on the bump commit |
| R3.2 | Slot collision: another lane takes `$V` between census and cut | R-AR-7 | High | Medium | T3.1 re-derives and re-exports `$V` immediately pre-cut and captures `TAGS_BASELINE` before T3.4; T3.6 REFUSES to stage unless (a) `git rev-parse "$V^{commit}" == "$B"`, (b) `releases/$V` does not exist, and (c) a foreign tag (absent from `TAGS_BASELINE` and pointing at a commit != `$B`) is not present; then re-derives/re-asserts BOTH populations immediately before stage (stage.sh:1264-1285 silently replaces an existing `releases/$V`); on collision re-derive and take the NEXT free slot above (never re-cut; holes burned) per release-03 |
| R3.3 | Tag clobber via `git fetch --tags` / `git push --tags` — local v0.27.5/v0.29.6 already diverge; fetch --tags exits 1 and can clobber locals | R-AR-7 | High | Low | release-02 enforced in T3.1/T3.4: single-refspec fetch, explicit refspecs, `ls-remote --tags` as the only tag truth; G3.3 greps the session log |
| R3.4 | FE provenance missing: bare `npm run build` produces no sidecar ⇒ `provenance-missing` refusal at L2 | — | Medium | Low | T3.5 uses `bash scripts/upgrade/_build_frontend.sh` (the wrapper stamps the sidecar; `stage.sh:348-354`) |
| R3.5 | Partial bump: `uv sync` runs AFTER the edits (`bump_version.py:117`); a post-edit death or a missing CHANGELOG rename leaves an incomplete release commit | — | Medium | Low | T3.3 `git show --stat` asserts the house fileset + clean `git status` BEFORE T3.4 tags; a partial state is repaired before tagging, never tagged-as-is |
| R3.6 | Floor-pair drift: a sibling phase unexpectedly touched `scripts/upgrade/**` / `daemon/plugin_subsystem/**` / `launcher.sh` / `dev.sh`, or a foreign lane's executor changes ride in on the T3.2 merge | — | High | Low | T3.1 pre-merge delta `git diff --name-only $(git merge-base origin/latest HEAD) HEAD --` (merge-base → lane tip = THIS lane only) + T3.2 post-merge lane-tip → merged-tip adjudication must both come back clean; if non-empty, STOP — a re-pin commit (pair = M in ONE bump commit, release-cut-02) is owed and is outside this file's commands |
| R3.7 | Stale `dist/` / `frontend/dist/` stub: a pre-existing build skips the rebuild and L2 then refuses (or worse, stages a stale artifact if a sidecar happens to match) | — | High | Low | T3.5 `rm -rf dist/ frontend/dist/` before any build (deployment-lifecycle rule) |
| R3.8 | L1 tip-identity red because the bump commit was pushed to the branch but `latest` was NOT advanced to B before staging | R-AR-9 | Medium | Low | T3.4 pushes `HEAD:latest` BEFORE T3.6 stages; G3.4 evidence includes the green L1 leg |

## 9. Exit criterion

Phase 3 is done when: the staged release dir `releases/$V/` (the slot T3.1 exported) exists on the install dir with a green 4-way sha256 identity; L1 + L2 passed WITHOUT override; the floor pair is verified EQUAL by live reads (D6-8) with the lane-contribution delta EMPTY; `releases/state.json` still shows `pending_op == null` / `pending_restart == null` and `current` still points at its pre-cut capture (`$C0` captured in T3.1); no promote ran, no nonce was minted; and all seven gate evidence sets are captured. The lane then STOPS — the live promote is the Emperor's ceremony.
