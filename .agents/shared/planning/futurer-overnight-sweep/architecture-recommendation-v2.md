# Architecture Recommendation v2 — the `futurer` Sweep Seam, Corrected Against a Spine That Does Not Exist Yet

**Commission:** a proactive overnight sweep in which the `futurer` agent reads the nest's own open work and produces prioritised advice for the front door (Ari) in its eight-part shape. **Recommends only.**
**Date:** 2026-12-23 · **Mode:** Standard Design — 3-worker fan-out (`security-design`, `data-flow-design`, `structural-design`), one skill per worker, fan-in via todo graph · **Lane:** worktree `/home/nea/ensemble-src-wt-futurer-overnight-sweep` @ `2e45d516b` (= `origin/latest` = live `v0.32.139`) · **Stage:** design only — no implementation, no commit, no push, no source file touched.
**Supersedes:** `.agents/shared/planning/futurer-overnight-sweep/architecture-recommendation.md` (v1) — **v1 is retained as the audit trail and is not overwritten.** Where v1 and this document disagree, **this document wins on the design**; v1's **verdict stands**.

---

## 0. VERDICT (inherited, unchanged) + WHAT CHANGED

> ### **COORDINATED — the sweep belongs inside the learning-engine spine. It is not a sixth surface.**
> The ruling and its evidence are unchanged: the surface census (six surfaces, two mechanisms), the "many surfaces, no spine" ruling (`wi-edee77a7`), and the rejection of a separate recurring surface all **stand**.

**What changed — v1's DESIGN rested on a job that does not exist:**

| # | v1's premise | Reality | Evidence |
|---|---|---|---|
| **X1** | *"one guarded section builder inside the **existing** `learning-engine-report` job"* | **There is no report job** — in `origin/latest`, in the live install, or on any branch. **Phase 5 (report + consumer) has ZERO commits.** | `git ls-tree origin/latest daemon/services/ \| grep -i learning` → empty; `/home/nea/agents-ensemble/current/daemon/services/learning_engine` → *No such file or directory*; the 19 branch commits touching `daemon/services/learning_engine/` are P1 (`5543b572c`, `a6d80a8d6`), P2 (`07ca3dc40` — the **contract as data**), P3 (`856e9944f`), P4 (`921dad153`) — **no report job, writer, consumer or lander**; 29 modules on the branch, none named `report.py`/`writer.py`/`consumer.py`/`lander.py` |
| **X2** | *"the spine's report job is **HOURLY**, so the nightly requirement is CONTAINED by it"* | **Contained by nothing.** The spine has a *contract*, not a *cadence*. Its planned report job is hourly with a ≥12 h-throttled reader; its directive cadence is weekly + on major events. **Neither is nightly.** | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:101` (D5.4a), `:918` (`IntervalTrigger(seconds=3600)`), `:31`/`:102` (≥12 h consumer); directive cadence in `wi-edee77a7` (Emperor, 2026-12-02) |
| **X3** | the seam is a **section** | A **ninth spine section is explicitly rejected**; the seam is a labelled **riding block**. | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226`; `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132`, `:371-383` |
| **X4** | *"the contract pack IS the integration seam"* — right instinct, **wrong shape**: v1 assumed the wiring was one call | The wiring is **one kwarg + two branch-side lines**, and the kwarg alone is **silently dropped** — a false-dark. | `report_schema.py:253` (`:261`), `:371-383`; branch pin `tests/unit/services/learning_engine/test_report_contract_schema.py:493` (`len(RIDING_BLOCK_IDS) == 5`) |
| **X5** | futurer grant: **"37 readers"** | **35 readers + 18 mutators = 53** — the figure is pinned in the repo. | `tests/unit/agents/test_futurer_agent.py:264-265` (`EXPECTED_RESOLVED_TOOLS = 53`, `EXPECTED_RESOLVED_READERS = 35`), `:715-724`; `agents/futurer/meta.json` → 15 allow / 58 deny (verified this pass) |
| **X6** | POK pointer slug `futurer-<kind>-<id>-<digest8>`, "≤240 chars" | Slug is **≤44**, hyphen-only (`[a-z0-9-]+`); 240 is the **body** budget. v1's template (underscores, full ids) is **rejected by the validator on every write**. | `daemon/services/pok_service.py:127` (`:595` enforced), `:125` (`:670` enforced) |

**What survives v1 unchanged:** the verdict; the six-surface census; the futurer's inability to read the nest (board / missions / anomalies); the futurer's 18 live mutators; the two-store home (board first, POK second); the reader-duty split (Path A mechanical / Path B Emperor-gated); the "board wins" split-brain rule; the M12 rule (unreadable ≠ absent).

---

## 1. THE CORRECTED BASE — what actually exists

### 1.1 The live tree (v0.32.139 = `origin/latest` = `2e45d516b`)

| Fact | Evidence |
|---|---|
| `agents/futurer/` — **5 files** (`meta.json`, `rule.md`, `soul.md`, `tools_note.md`, `workflow.md`) — **IS** in the live tree | `git ls-tree -r --name-only origin/latest agents/futurer`; adding commit `6d6249b61` ("feat(futurer): land the futurer decision adviser (charter + grant)") |
| futurer grant: **15 allow categories / 58 deny names / team `[worker, explorer, governor]`** | `git show origin/latest:agents/futurer/meta.json` (read this pass) |
| effective tool set: **53 tools = 35 readers + 18 mutators** | `tests/unit/agents/test_futurer_agent.py:264-265` |
| the 18 mutators | `convene_council`, `convene_council_with_skill`, `send_message`, `spawn_instance`, `pok_upsert`, `pok_gate_answer`, `report_anomaly`, `inner_soul`, `todo_clear`, `todo_list_create`, `todo_list_update`, `todo_graph_create`, `todo_graph_update`, `todo_graph_update_subtask`, `todo_graph_add_edge`, `todo_graph_add_subtask`, `todo_graph_remove_edge`, `todo_graph_remove_subtask` |
| `daemon/services/learning_engine/` | **ABSENT** from `origin/latest` and from the live install |
| **no instance-level tool-override seam exists** | `daemon/tools/instance.py:3577-3585` — `create_instance_tools(manager, current_instance_id, agent_id, version_tag, *, parent_id, source_type)` — **no** `tools_override` / `allowed_tools` / `extra_deny`; a repo-wide grep for those names returns no override seam |

### 1.2 The spine (branch-only, unmerged, untagged — **not** live)

| Fact | Citation (branch = `origin/feature/learning-engine`, tip `921dad153`) |
|---|---|
| the report **contract** exists as pure data; the report **job/writer/consumer** does not | `daemon/services/learning_engine/report_schema.py` (Phase 2, `07ca3dc40`) |
| 8 spine sections, fixed order | `report_schema.py:72` (`SPINE_SECTION_FIELDS`), `:75` (`SPINE`), `:127` (`SPINE_ORDER`) |
| 5 labelled **riding blocks** | `report_schema.py:132` (`RIDING_BLOCKS`), `:166` (`RIDING_BLOCK_IDS`) |
| `render()` renders riding blocks **only** from the tuple; a supplied key outside it is **silently dropped** | `report_schema.py:275` (signature), `:253`/`:261` (`if block_id in supplied`), `:371-383` (the `for spec in RIDING_BLOCKS:` loop) — probe-verified: an unknown key renders nowhere, with no error |
| absent content renders **in place** | `report_schema.py:169` (`DEFAULT_ABSENT_REASON`), `:206-222` (`_require_content_shape`) |
| value shape is **enforced** | `report_schema.py:397` (`assert_value_shape`); `daemon/services/learning_engine/value_shape.py:89-130` (`:106-111` — a mapping naming any of the four value fields must carry all four; `:125-130` — a bare numeric leaf outside a value block is **refused**; `:123-124` — `bool` is exempt) |
| secret-free is **enforced** | `report_schema.py:398` (`assert_secret_free`); `value_shape.py:236-296` (`:150-169` — credential shapes **and absolute host paths** `/home/…`, `/tmp/…`; `:259-265` — credential-named keys may hold only a `sha256[:12]` prefix; `:176-206` — the generic opaque-token rule, ≥32-char mixed-case runs) |
| the report artifact is a **file**, written by a **daemon-side** writer; the executor is not an agent instance | `phase5-plan.md:97` (D5.1) — `<data_dir>/reports/learning-engine/<batch_id>.html` + `.json` |
| reports land as **PENDING board items** (board `todo`), one per action group, authored `daemon:learning-engine` | `phase5-plan.md:100` (D5.4); `decisions.md:275` (D5.8 — disposition is a **JOIN over board items by batch tag**, no fifth status, no second ledger table) |
| two hourly `JobSpec`s planned; the consumer is throttled to **one ari spawn per ≥12 h** | `phase5-plan.md:101` (D5.4a), `:102` (D5.5), `:31`; `decisions.md:76` (C4) |
| **the engine tick is never held** for an agent turn | `phase5-plan.md:103` (D5.6, AMD-6) — "**THE ENGINE TICK IS NEVER held** … there is no wait" |
| the report path is **never-raises**: a failed section renders `SECTION_UNAVAILABLE(<class>)`, the run still reaches `SUCCEEDED` | `phase5-plan.md:122` (D5.24), `:320` (G5.16) |
| the consumer's ari duty is discharged through the **DB-versioned prompt lane** (HUMAN-SESSION-ONLY approve) | `phase5-plan.md:423-436` (§11.5) |

---

## 2. THE SEAM SHAPE — **S3, a code-heavy hybrid** — and what is rejected

### 2.1 The pick, stated precisely

> **S3 — HYBRID, code-heavy.** The **code half** is a dormant, flag-gated, contract-pinned **daemon-side provider** (`daemon/services/futurer_sweep/`): subject selection, digest/dedupe, the consult dispatch, the riding-block production, and the **writer** (board note + POK pointer). The **prompt half** is the **reader duty and nothing else** — Ari reads the pointer and the notes, and records the disposition. It ships by **Path A** (mechanical: POK injection + an explicit `pok_query` fallback + an Ari-authored board rule) — **no prompt-artifact edit in this lane**.

| Concern | Which side carries it | Why |
|---|---|---|
| **Dedupe / idempotency** | **CODE (daemon)** | only the daemon can compute a canonical digest of open-state facts; a prompt re-derives it unreliably |
| **Home** (where the advice lands) | **CODE (daemon)** | the writer must be daemon-side (§4); an agent-written home is the thing §4 forbids |
| **Disposition** (act / defer / reject, the pick) | **CODE** writes the *recommendation*; **PROMPT** records the *decision* | the board has no act/defer/reject column — both live in note text; the sweep's note states the **recommendation**, Ari's note states the **decision** |
| **Reader duty** | **PROMPT** | judgement is Ari's; the code cannot read for it |
| **Selection of subjects** | **CODE (daemon)** | the futurer cannot read board/missions/anomalies at all (§3) |

### 2.2 Why S3, in one paragraph

**S1 alone** (daemon provider, no prompt half) would ship a producer whose output nobody is obliged to read — the Emperor's loop is *"report → ari reads, summarizes, filters → act or defer with a recorded reason → disposition feeds the next report"* (`wi-edee77a7`), so the reader duty is the loop-closing half and cannot be dropped; a provider that only writes pointers produces a growing, unread ledger — the rot this house already fights. **S2 alone** (prompt-level duty) cannot carry the load-bearing guarantees: the dedupe key is a digest of open-state facts that only the daemon can compute canonically; "recommends only" would be *conventional*, not structural, because the futurer's static grant leaves **18 mutators** live (including `pok_upsert`, `pok_gate_answer`, `spawn_instance`, `send_message`, `convene_council*`); and the subject selection must be read-only and daemon-side, because the futurer **cannot read** the board (`BOARD_AUTHORIZED_AGENTS = {"ari"}`, `daemon/tools/board_tools.py:104`), missions, or anomalies (it holds `nest-report` = **write** `report_anomaly`; `nest-report-read` is privileged — `daemon/tools/_tool_registry.py:1575-1588`), so a prompt-level duty would either widen a binding grant or re-implement subject selection inside an LLM's head. **S3 keeps every guarantee where a machine can enforce it (selection, digest, idempotency, writes) and keeps only judgement where judgement belongs (Ari), while buying the reader duty without touching a DB-versioned prompt artifact** (Path B is Emperor-gated).

### 2.3 What is REJECTED, and why

| Rejected | Why |
|---|---|
| **S2 — pure prompt-level duty** | §2.2; plus Path B needs the Emperor's human-session approval |
| **S1 — pure daemon provider with no reader half** | §2.2 — the loop never closes; the advice has no reader |
| **a sixth timer / a new recurring surface** | the commission and `wi-edee77a7` ("Many surfaces, no spine"). The provider registers **no** `JobSpec`, **no** `source_configs` row, **no** timer. It is **pull-only** |
| **v1's "inside the existing `learning-engine-report` job"** | the job does not exist in any tree (§0 X1) |
| **a ninth spine section** | `decisions.md:226` — "adding a ninth spine section" is a named rejected option; riding blocks are the extension seam |
| **feeding `proposed_actions[]`** | D5.26 (`phase5-plan.md:106`) binds that array to an **action/disposition** contract (`group_id`, `depends_on`, `status: done\|failed`, `failure_note`, `requeue_marker`, `retry_count`/`retry_cap=2`, one board item per GROUP). **Advice is not an action** — routing it there would make recommendations look like approved actions and drag them into the spine's disposition JOIN. Promoting picks later is a separate decision (§10) |
| **a new disposition table / a new ledger** | `decisions.md:78` (C6) — "DISPOSITION LEDGER = A JOIN, NOT A TABLE"; the sweep's ledger is the **board note timeline**, which already exists and is append-only |
| **letting the futurer write anything** | §4 — `pok_upsert` is effective for it today, and `spawn_instance` → `worker` (`bash`, `write_file`, `edit_file`) is live |

---

## 3. THE CONTRACT — what the spine's report phase must call

### 3.1 The seam as the spine will meet it

The spine's writer will pass one kwarg. The sweep's contribution is **one riding block**, content by id:

```python
# the spine's P5 writer (does not exist yet — Phase 5 has zero commits) will call:
render(
    ...,
    riding_block_content={**build_riding_blocks(ctx), **other_providers},
    ...
)
```

`build_riding_blocks` is the **live-tree registry** the spine calls; it contains exactly one provider today (the sweep). The spine must not know which providers exist — that is what makes the later change a *registration*, not a call-site rewrite.

### 3.2 The provider's signature, inputs, outputs

```python
# daemon/services/futurer_sweep/provider.py
BLOCK_ID = "futurer-sweep"

def build_sweep_block(ctx: SweepContext) -> Mapping[str, Any]:
    """The CONTENT for riding block `futurer-sweep`. NEVER RAISES.

    Returns a mapping that satisfies the spine's enforced contract:
      assert_value_shape  (branch value_shape.py:89-130)  — every numeric leaf
        sits INSIDE a value block {"value","method","coverage","timestamp"}; a
        mapping naming any of those four fields carries ALL FOUR.
      assert_secret_free   (branch value_shape.py:236-296) — no credential
        shapes, no absolute host paths, no >=32-char mixed-case runs.
    """
```

`SweepContext` (inputs): `project_id: str` · `batch_id: str` (the spine's batch id) · `timestamp: str` (ISO — stamped into every value block) · `report_route: str` (**relative** route only, e.g. `/views/reports/learning-engine/<batch>.json` — an absolute path is refused by the secret-free rule) · `armed: bool` (the flag; default OFF) · `subjects: Sequence[Subject] | None` (when `None`, the provider selects them itself — daemon-side, read-only, §4).

Output (a **mapping** — a bare string is refused by `_require_content_shape`, `report_schema.py:206-222`):

```
{
  "state": "ADVISED" | "ADVISED-PARTIAL" | "SUPPRESSED" | "UNARMED" | "UNAVAILABLE",
  "advisory_count": {value, method, coverage, timestamp},        # a VALUE BLOCK
  "pending_count":  {value, method, coverage, timestamp},
  "subjects": [
    { "subject": {"kind": "board-item", "id": "wi-edee77a7"},
      "digest": "<full 64-hex>",                                  # string, not a number
      "advice": {"near_future","far_future","quick_win","urgent",
                 "can_delay","advantages_and_tradeoffs","pick","confidence"},
      "home": {"board_item": "wi-edee77a7", "pok_slug": "futurer-bi-wi-edee77a7-1a2b3c4d"},
      "recommendation": "act" | "defer" | "reject" }               # the futurer's PICK
  ],
  "source": {"branch": "origin/feature/learning-engine", "sha": "921dad153…"}
}
```

The eight-part order is the futurer's own contract — **Near future · Far future · Quick win · Urgent · Can delay · Advantages and tradeoffs · The pick · Confidence** (`agents/futurer/soul.md:33-44`; corroborated at `reconciliation-evidence.md:141`).

### 3.3 Failure behaviour — never raises, and never lies

| Condition | Behaviour | Anchor |
|---|---|---|
| provider raises anywhere | the caller wraps it; the block renders `UNMEASURABLE("the futurer sweep could not produce advice for this batch")` and the spine counts it (`report_sections_failed`) | `phase5-plan.md:122` (D5.24), `:320` (G5.16) |
| flag OFF (dormant default) | `UNMEASURABLE("the futurer sweep is not armed")` — **and no side effect at all** | §7 |
| `futurer` absent from the running release (rollback to `v0.32.131`, unregistered agent) | `UNMEASURABLE("the futurer agent is not present in this release")` + a **counted** skip. **No import-time lookup of `agents/futurer`** — the probe is at call time | v1 §4 (retained) |
| a board/POK **read** fails | **never** mint "no change": emit the named unknown `DISPOSITION_UNREADABLE(joins_or_overflow)` | M12 — `daemon/services/system_schedules/seeder.py:138`, `:161` (v1 §7.2 citation) |
| board open items exceed the list cap | the dedupe scan is **incomplete** (`board_list` caps at 200, no offset — `daemon/services/board_service.py:404-425`, `:543-555`) → emit `DISPOSITION_UNREADABLE`, never "all complete" | `decisions.md:78` (C6 limits) |

### 3.4 The dedupe / idempotency key — confirmed, and **improved**

v1's key: `project_id + subject-kind + subject-id + sha256(sorted open-state facts)[0:8]`. **The shape is right; the resolution is wrong and the storage is incomplete.**

```
subject_key = project_id + "|" + subject_kind + "|" + subject_id
digest      = sha256(canonical_json(subject_open_state_facts))     # FULL 64-hex
```

| # | Improvement over v1 | Why it matters |
|---|---|---|
| **D1** | **Canonical serialisation**: sorted keys, sorted lists, **no volatile fields** (`updated_at`, run ids, timestamps) | otherwise every tick re-digests and the sweep re-raises forever |
| **D2** | **Lookup on the FULL digest**; the 8-char prefix is **display/slug only** | 32 bits is too weak as a lookup key over a growing corpus; v1 used the prefix AS the key |
| **D3** | the **kind is inside the key** | `board-item` / `mission` / `lane` / `anomaly` / `open-question` ids live in different namespaces and can collide |
| **D4** | the marker is persisted in **both** stores: the **board note** (append-only, durable, survives any POK eviction) **and** the POK slug (same slug + same content = no-op echo) | the POK echo alone is insufficient: a **changed** digest yields a **new** slug (a new row), not a supersede of the old one — the board note timeline is the durable disposition carrier |
| **D5** | the **POK slug must satisfy the validator**: `[a-z0-9-]+`, **≤44 chars** (`daemon/services/pok_service.py:127`, enforced `:595`). The body is **≤240** escaped (`:125`, enforced `:670`) | the v1 template (`futurer-<subject-kind>-<subject-id>-<digest8>`, underscores + full UUIDs) is **rejected on every write** |

**Slug form (short kind codes, hyphenated, ≤44):** `futurer-bi-wi-edee77a7-1a2b3c4d` (34 chars) · kinds `bi` board-item, `mi` mission, `ln` lane, `an` anomaly, `oq` open-question.

**The four cases (v1 §7.2 retained, with D2/D4 applied):**

| case | condition | behaviour |
|---|---|---|
| **suppress** | marker present **and** its FULL digest == current digest | **no write at all** |
| **never re-raise** | digest unchanged **and** a disposition is recorded | suppress |
| **supersede** | digest **changed** | new advice; new slug; the prior POK row is superseded (`intentional_supersede`); the memo carries the delta since last |
| **M12** | a read **fails** | **never** mint "no change" — emit a named unknown |

---

## 4. THE SUBJECT SIDE — selection is daemon-side, and read-only

**Constraint (verified):** the futurer holds the **write** category `nest-report` (`report_anomaly`), **not** `nest-report-read` (privileged — `daemon/tools/_tool_registry.py:1575-1588`); `board` is not granted and is privileged with `BOARD_AUTHORIZED_AGENTS = {"ari"}` (`daemon/tools/board_tools.py:104`, `_tool_registry.py:619-641`); missions are not granted. **So the futurer cannot see the nest's open work — the host must carry it.**

**Subject-selection interface (daemon-side, service-level reads, no agent, no tool call):**

```
Subject = {
  "kind":    "board-item" | "mission" | "lane" | "anomaly" | "open-question",
  "id":      "<stable id>",
  "title":   "<one line>",
  "facts":   {<the subject's OWN open-state facts — canonical, sorted, no volatile fields>},
  "digest":  "<full 64-hex sha256 of facts>",
  "priority": <int>,
  "readers": ["<the reader tools the futurer holds that can corroborate this subject>"]
}
```

* Selection is **bounded** (≤N subjects; ≤M chars per subject) and **prioritised** — the sweep's job is to select, the futurer's job is to advise.
* Reads come from existing services (board service, job queue, anomalies, project future/history) — **read-only**; the provider holds **no** board-write, no ledger-write and no release-dir handle.

**Evidence-bundle interface (the only channel of nest state to the futurer):**

| Channel | Bound | Note |
|---|---|---|
| the consult job's **message** | ≤4000 chars (`_TASK_CONTEXT_MAX_CHARS`, `daemon/tools/instance.py:130`) — per-subject facts, top-N only, plus the digest list | the envelope is a **pointer**, not the evidence |
| a **staged file** with the full fact set | path passed in the message | the blueprint's rule: a large artifact cannot be relayed verbatim — stage it and pass the PATH. The futurer's `filesystem` grant is read-only (`write_file`/`edit_file` denied) and workspace-bounded (`daemon/tools/workspace_guard.py:32-70`) — **the writable-and-readable root for the staged file is UNVERIFIED** (see §9) |

The bundle must be **secret-free** by construction (no credentials, no absolute host paths) — the report's secret-free rule applies to the artifact, and the bundle is the artifact's input.

---

## 5. THE HOME + THE WRITER

### 5.1 Home — board first, POK pointer second

| Store | Carrier | Constraints (verified) |
|---|---|---|
| **BOARD (primary)** | one **note** per `(subject, digest)`, appended to the **subject's own board item** | notes are **append-only**, FK **NO ACTION**, no `updated_at`, no delete path (`daemon/models/board.py:49-54`, `:311-329`); the note INSERT is in the **same transaction** as the status write (`daemon/services/board_service.py:219-313`); **no length cap** on a note (only the title, 512) |
| **POK (index, second)** | one pointer row per `(subject, digest)` | slug `[a-z0-9-]+` ≤44 (`pok_service.py:127`/`:595`); body ≤240 escaped, single paragraph, fence-free (`:125`/`:670`, `:297`); same slug + same content = **no-op echo**; changed content = **supersede** (agent-tier rows are supersedable by a non-curator — `pok_service.py:338`, `:1193-1227`); admission is **refuse-never-evict** (`:140` cap 2048, `:162` family max 6) |

**The board is one global namespace** (`board_items` / `board_notes` / `board_item_tags`); the house ruling that **the board is the home from 2026-12-20 21:45Z** is board item `wi-728e3cd1` (commission-provided; not verifiable from the repo — see §9).

**Where the disposition lands — note text.** The board's status vocabulary is `todo | in_progress | blocked | done` (`daemon/models/board.py:101-118`); **there is no act/defer/reject column anywhere**. So:

* the **sweep's writer** appends a note whose text carries the *recommendation*: `futurer-sweep · recommendation: act|defer|reject (RECOMMENDED — not executed) · digest: <full> · batch: <batch_id> · advice: <eight parts, condensed>`;
* the sweep **does not change status** — it does not act;
* **Ari's** reader duty records the *decision* in its own note on the same item (board authority: `BOARD_AUTHORIZED_AGENTS = {"ari"}`).

For subjects that are **not** board items (missions, anomalies, open questions), the note lands on a **sweep-owned board item** authored `daemon:futurer-sweep` — the daemon-writes-the-board precedent: `daemon/services/decision/overlay.py:123` (`BOARD_AUTHOR = "ensemble-daemon"`), write at `:1080`; `daemon/services/pok_librarian.py:1197` (`daemon:pok-librarian`); `daemon/repositories/source/maintenance_seed.py:158` (`daemon:central-maintenance`); `daemon/services/anomaly_service.py:1091-1140`.

### 5.2 The writer's interface — **daemon-side, never the futurer**

```python
# daemon/services/futurer_sweep/writer.py
class SweepWriter(Protocol):
    def write_advisory(self, subject: Subject, advice: Advice, *,
                       digest: str, batch_id: str, timestamp: str) -> WriteReceipt: ...

@dataclass
class WriteReceipt:
    board_item_id: str
    board_note_id: str
    pok_slug: str
    pok_outcome: str        # created | superseded | noop | refused
    superseded: bool = False
```

**Write order: BOARD FIRST, POK SECOND.** The two stores are not one transaction, so the order is the split-brain rule: a failed POK write leaves a board note that the next pass re-links; a failed board write leaves **no** orphan pointer. **The board wins** — its note timeline is the authoritative disposition; the POK row is the index, superseded on the next pass that observes a closed disposition.

**What the writer may write — the complete allow-list:**

1. one board **note** per `(subject, digest)` on the subject's item or the sweep anchor item;
2. one POK **pointer** row per `(subject, digest)`.

**What it may not write:** board **status** (the sweep does not act) · any board item other than the sweep anchor · the project ledger (`project_history_add` is denied to the futurer and is the ledger the sweep must never touch) · any new table or migration · `releases/<v>/` (the retention defect that deleted the tool-usage digest — v1 §5) · `.agents/` files · any credential store.

**Why the writer must be daemon-side:** `pok_upsert` and `pok_gate_answer` are **effective** for the futurer today (category `pok` is allowed; those two names are not denied) and `spawn_instance` → `worker` (`bash`, `write_file`, `edit_file`) is live. The futurer's turn therefore returns **data** (the eight-part answer as its final message) and the **daemon** persists it.

---

## 6. THE READER DUTY — Path A ships; Path B is the Emperor's

### 6.1 Path A — mechanical, **no approval required** — **this lane ships it**

1. **The POK pointer, injected** by `daemon/services/pok_ari_seam.py:104-160` — ⚠️ **dispatch-gated, not turn-gated**: it fires once per `(instance, project)`, so a pointer written while Ari is idle is **not** injected into her next turn unless she dispatches to that project. **⇒ the reader duty must carry an explicit `pok_query` fallback** (`futurer-*` slugs) — v1's "strongest available mechanism" claim is weaker than stated, and this lane states the stronger claim *with* the fallback.
2. **The board notes** — the advice sits on the subject's own item, where Ari already looks; the `futurer-sweep` anchor item carries the non-board subjects.
3. **An Ari-authored board rule item** — Ari holds full board authority today, so **Ari** (not this lane) writes the standing rule: *on a spine report arrival, read the `futurer-*` pointers and the sweep notes, weigh the picks, record the decision as a note on the same item.*

### 6.2 Path B — prompt-artifact — **the Emperor's decision, not this lane's**

`POST /api/prompts/versions` → `submit` → **HUMAN-SESSION-ONLY approve** → select by tag: `daemon/routers/prompts.py:803` (create), `:702` (submit), `:618` (approve), `:830` (select); `_require_human_lane` in `daemon/services/prompt_version_service.py:1226-1289` — a bearer token gets **403 `HUMBLE_LANE_REQUIRED`/`HUMAN_LANE_REQUIRED`**. Runtime prompt writes are **refused** at two `daemon/tools/filesystem.py` sites (`write_file` ~`:2269-2272`, `edit_file` ~`:2765-2772`) by `daemon/tools/prompt_artifacts.py:265` (`check_write`); the baseline `agents/.prompt-artifacts.sha256` (DEPTH-2 `.md` only) is re-stamped by `scripts/protection/generate_prompt_artifact_baseline.py` **in the same commit**.

> **Not shipped by this lane.** The spine's own consumer duty takes the same route (`phase5-plan.md:423-436`).

---

## 7. THE NON-MUTATION BOUNDARY — structural, not conventional

**The problem:** the futurer's static grant leaves **18 mutators** effective, and `spawn_instance` → `worker` (`bash`/`write_file`/`edit_file`) plus `convene_council` → `worker` are live laundering paths. The v1's own finding stands: *"recommends only is currently convention, not structure"*.

**The four guards:**

| # | Guard | Enforcement point | Status |
|---|---|---|---|
| **G1** | **The consult turn holds ZERO mutators.** The turn's tool set is the futurer's 35 **readers** only — every mutator denied **by construction** | **requires a new seam**: `daemon/tools/instance.py:3577-3585` (`create_instance_tools`) takes **no** tools override; the filter is agent-identity-bound (`_apply_tool_filter`, `:8255`; `resolve_tool_filter`, `:471`). The developer adds an optional `tools_override` (allow/deny) merged into `_apply_tool_filter`, **persisted on the instance row** so restore/revive paths honour it | **TO BUILD** |
| **G2** | **The write step is daemon-side.** The turn returns data; the writer persists (§5.2) | the consult dispatcher + `SweepWriter` | **TO BUILD** |
| **G3** | **No delegated write.** With `spawn_instance` / `send_message` / `convene_council*` removed, there is no path to a mutator-bearing agent at all (worker grants `bash`, `write_file`, `edit_file`; the governor's team includes `worker`) | a consequence of G1 | **TO BUILD** |
| **G4** | **Audited, not asserted.** Each consult records the **hash of its resolved tool registry**; after the turn, an audit asserts **zero** new rows in every mutating table — `anomaly_reports`, `project_operating_knowledge`, `pok_write_gate_ledger`, `job_queue_items`, `board_items`/`board_notes`, `instance_todo_graphs` — inside the turn window | the consult record + the audit | **TO BUILD** |

**The proof that the futurer's own turn cannot write anything:**
(i) its registry is reader-only **by construction** (G1) — the resolved set is asserted at build time and its hash is recorded; (ii) with no mutators there is **no** spawn path, hence no delegated write (G3); (iii) the post-turn audit shows **zero** new rows in every mutating table (G4) — and if any row appears, the advice is **discarded** and a `SWEEP_ADVICE_REJECTED` note is written instead; (iv) **no import-time agent lookup** — the capability probe is at call time (an agent may be absent after a rollback).

**What the daemon-side writer may make** is enumerated in §5.2 — an allow-list of exactly two write kinds.

---

## 8. CADENCE — one paragraph

**The sweep has no cadence of its own: it is pull-only.** The provider registers **no** `JobSpec`, **no** `source_configs` row and **no** timer — the commission and `wi-edee77a7` ("Many surfaces, no spine") forbid a sixth periodic surface, and a provider that owns a clock is precisely that surface. **The sweep therefore runs exactly when the spine's report runs, and not otherwise — and the spine's report does not exist yet** (Phase 5 has zero commits on any branch; `daemon/services/learning_engine/` is absent from `origin/latest` and from the live install), so today the sweep does not run at all. **What the spine's cadence is, the spine's two documents disagree, and neither of them is nightly:** the Emperor's directive in `wi-edee77a7` (2026-12-02) asks the engine to "review our own system knowledge/experience **weekly** or based on **major events**", while the spine's implementation plan lands a **HOURLY** report job (`phase5-plan.md:101` D5.4a; `:918` `IntervalTrigger(seconds=3600)`) whose **reader** is throttled to **one ari spawn per ≥12 h** (`:31`, `:102` D5.5; `decisions.md:76` C4 — "the 12 h backoff throttles the CONSUMER, never the report"), which yields at most one reader per half-day and not one per night; **no spine document states "weekly + on major events" as the report cadence** (the only "weekly" strings in the planning directory refer to the pre-existing `central-maintenance-weekly-v2` agent, `decisions.md:88` C16). **This design therefore does not assert that a nightly sweep is covered** — the commission's word "overnight" is satisfied only insofar as the spine's own tick falls in that window (the house's sleep window is 23:00–07:00 ICT and no recurring surface fires between 00:00 and 05:00 local, `reconciliation-evidence.md:110-116`), and this lane makes no claim about it; **if the Emperor wants a nightly sweep, that is a change to the spine's directive cadence in `wi-edee77a7`, not a new surface** — this design adds no sixth timer, no new schedule row and no new `JobSpec`.

---

## 9. THE ANTI-DEAD-CODE MEASURE

**The house's recurring failure is "a live thing made to look dead by an operator surface"; a dormant provider is the inverse shape — it can (a) render nothing **silently**, (b) rot against a moving branch contract, or (c) be mistaken for armed.** Four measures:

**M1 — the contract test that pins the seam (fails LOUD, never skips).**
`daemon/services/futurer_sweep/contract_pack.py` is **pure data, stdlib only** — it **vendors** the branch's `SPINE_ORDER` (8 ids), `RIDING_BLOCK_IDS` (5 ids), `VALUE_FIELDS`, the `render()` signature, and `SOURCE_SHA = 921dad1533fc9a270eb34a333c6d8a2529be9776` + `SOURCE_SHA256`. The drift test reads the branch blob (`git show origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py`), parses it, and asserts the ids/signature match the vendored pack — **if the branch ref is absent the test FAILS, never skips**; a moved schema must be loud. It also re-asserts the **wiring obligation**: once the spine lands, `RIDING_BLOCK_IDS` must **contain** `"futurer-sweep"`, and the pack must then be retired in favour of the real import.

**M2 — the silent-drop guard.** A supplied riding key that the vendored `RIDING_BLOCK_IDS` does not contain is **silently discarded** by `render()` (`report_schema.py:253`/`:261`, `:371-383` — probe-verified). The live provider therefore **refuses to emit a block id the vendored pack does not contain**, and a test asserts that refusal — so the sweep can never be wired into a key the spine will drop. *This is why the kwarg alone is not a safe wiring (§10).*

**M3 — dormancy is proven, not assumed.** With the flag OFF, the provider registers **no** engine `JobSpec** (no `engine_jobs` row), **no** timer/asyncio task, **no** `source_configs` row, **no** file write, and has **no** import-time side effect (row-count before/after import) — mirroring the spine's own "SHIPS DORMANT" doctrine (`decisions.md:74`) and the engine's killswitch ladder. It is also recorded as a **known-dormant surface**, so the spine's surface census under-counts nothing — a flag-off provider invisible to the census is the "listing that hides live things" defect in reverse.

**M4 — the exact wiring, when the spine lands** (named file:line on the branch):

| leg | where | what |
|---|---|---|
| **1** | `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132` | add **one** `RIDING_BLOCKS` entry `{"id": "futurer-sweep", "title": "the futurer sweep", "source": "futurer-sweep lane", "owner": "futurer-sweep lane"}` — `RIDING_BLOCK_IDS` derives at `:166` |
| **2** | `origin/feature/learning-engine:tests/unit/services/learning_engine/test_report_contract_schema.py:493` | `assert len(rs.RIDING_BLOCK_IDS) == 5` → `== 6` (and the disjointness assertion at `:492` stays) |
| **3** | the spine's P5 writer — **does not exist yet** (Phase 5 = 0 commits) | pass `riding_block_content={**build_riding_blocks(ctx)}` at its `render(...)` call — `render()`'s kwarg is at `report_schema.py:275`/`:283` |
| **4** | the live tree | delete `contract_pack.py`; import the real module; flip M1 to assert equality |

⇒ **the "one-liner" is one kwarg plus two branch-side lines**, and the branch-side lines are **mandatory** — leg 3 alone renders nothing, silently.

---

## 10. THE CORRECTED RELEASE STATE

| Fact | Value | Evidence |
|---|---|---|
| **v0.32.139 is PROMOTED** — not staged | `2026-12-23T07:54:27Z` — "promote v0.32.139 committed (gate+soak green; previous=v0.32.131; verify_elapsed_s=80s)" | `/home/nea/agents-ensemble/releases/state.json` → `current=v0.32.139`, `previous=v0.32.131`; the `staged` entry at `:07:36:16Z` precedes it |
| **the tag annotation is STALE** | `v0.32.139 — futurer decision adviser; **staged only, not promoted**` | `git tag -n30 v0.32.139` — it contradicts the journal by 19 minutes; a one-line text defect that will mislead the next reader |
| **no tip ambiguity** | `v0.32.139^{commit}` == `origin/latest` == `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` | `git rev-parse` |
| **the futurer IS in the live tree** | 5 files, commit `6d6249b61` | `git ls-tree -r --name-only origin/latest agents/futurer` |
| **the spine is NOT** | `daemon/services/learning_engine/` absent from `origin/latest` **and** from `/home/nea/agents-ensemble/current/` | `git ls-tree`; `ls` → *No such file or directory* |
| **the spine branch** | 19 commits ahead of `origin/latest`, tip `921dad153`, **no tags**, **not an ancestor** of `origin/latest` | `git log --oneline origin/latest..origin/feature/learning-engine \| wc -l` = 19; `git tag --points-at` → none; `git merge-base --is-ancestor` → false |
| **livez** | `version 0.32.139` | commission-verified (this lane made **no** live contact — fence) |

⇒ **The dependency that actually blocks the sweep is the SPINE'S REPORT PHASE, not the futurer.** The futurer is live, present and readable; the seam's far side does not exist yet — which is precisely why the seam must be dormant, flag-gated and contract-pinned until it does.

---

## 11. WHAT THE DEVELOPER MUST BUILD

| # | Deliverable | Where | Notes |
|---|---|---|---|
| **1** | **the vendored contract pack** (pure data, stdlib only) | `daemon/services/futurer_sweep/contract_pack.py` | `SPINE_ORDER`, `RIDING_BLOCK_IDS`, `VALUE_FIELDS`, `BLOCK_ID`, `SOURCE_SHA`, `SOURCE_SHA256` |
| **2** | the **tool-override seam** (the load-bearing one) | `daemon/tools/instance.py:3577-3585` (`create_instance_tools`) + `_apply_tool_filter` (`:8255`) | an optional `tools_override` (allow/deny) merged into the filter, **persisted on the instance row** so restore/revive honour it; the consult turn resolves to the **35 readers only** |
| **3** | the **daemon-side subject selector** | `daemon/services/futurer_sweep/subjects.py` | read-only service reads; canonical facts; full 64-hex digest; bounded + prioritised |
| **4** | the **consult dispatcher** | `daemon/services/futurer_sweep/consult.py` | enqueue **ONE** futurer job on an existing queue — precedent `daemon/services/blueprint_job_helper.py:129-161` (`get_by_name(project_id, "system_background_queue")` → `job_queue_service.enqueue(agent_id=…, queue_id=…, metadata={"trigger": "futurer-sweep-consult"}, idempotency_key=…)`, `daemon/services/job_queue_service.py:1465`; single-flight by `concurrency_limit=1` (`daemon/repositories/job_queue/models.py:195`, `:224-236`) and the idempotency index (`:282-306`); the readers-only tool override from #2; the bounded bundle + staged file path; **never blocks the spine's tick** (`phase5-plan.md:103` D5.6) |
| **5** | the **daemon-side writer** | `daemon/services/futurer_sweep/writer.py` | board note first, POK pointer second; board-wins; no status change; allow-list of exactly two write kinds (§5.2) |
| **6** | the **block producer + registry** | `daemon/services/futurer_sweep/provider.py` | `build_sweep_block(ctx)` → value blocks, secret-free, **never raises**; `build_riding_blocks(ctx)` is the spine's one kwarg; the registry refuses an id the vendored pack does not contain (M2) |
| **7** | the **tests** | `tests/unit/services/futurer_sweep/` | drift test (M1, fails loud, never skips); silent-drop refusal (M2); dormancy (M3 — no `engine_jobs` row, no timer, no `source_configs` row, no import side effect); value-shape + secret-free conformance of a produced block; writer idempotency (same digest → **no** second note; changed digest → new note + supersede); consult audit (zero rows in the mutating tables) |
| **8** | **Ari's board rule item** | the board — **written by Ari**, not by this lane | the standing rule: read the `futurer-*` pointers + the sweep notes, weigh the picks, record the decision on the same item |
| **9** | **NOT built here** | Path B prompt-artifact version | the Emperor's approval (§6.2) |

**Two-stage flow (forced by D5.6, not by preference):** the spine's report tick calls the provider, which selects subjects, computes digests, enqueues **at most one** consult, and renders the block from the **persisted** advice plus a pending count — **no LLM call inside the tick**; the consult's answers land afterwards via the daemon-side writer and appear in the **next** report.

---

## 12. APPROACH COMPARISON (the five axes)

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **S1 — daemon-level provider only** | Med — one package, one registry, one writer | High — selection is bounded and daemon-side; subject count is the only lever | Med — dormant code with no reader is a rot surface | 🔴 the advice has **no reader**; the loop never closes | Low | **Rejected** — incomplete: the reader duty is the loop-closing half |
| **S2 — prompt-level duty** | Low up front, Med later | Low — selection and digest inside an LLM's head; unbounded cost per turn | Low — no machine-checkable invariant survives | 🔴 "recommends only" is conventional (18 live mutators); dedupe is unreliable; needs Path B (Emperor) | Med (re-derives daemon work per turn) | **Rejected** |
| **S3 — hybrid, code-heavy (SELECTED)** | Med — provider + writer + the tool-override seam | High — bounded selection, canonical digest, single-flight consult | Med-High — every invariant is code; the prompt half is one rule | 🟡 the tool-override seam is new daemon-wide surface (blast radius) — mitigations §7 | Med — one new package + one seam | **SELECTED** — dedupe, home and disposition all on the code side; the prompt side carries the reader duty only |

---

## 13. DECISIONS PENDING · OPEN QUESTIONS · UNVERIFIED

**Decisions pending (the leader/user must decide):**
1. **The Emperor — Path B:** approve a staged `ari` prompt-artifact version carrying the reader duty (human-session-only approve; baseline re-stamp in the same commit), or ratify **Path A** as sufficient.
2. **The Emperor — the cadence:** the sweep inherits the spine's cadence, and the spine's directive (weekly + major events) and its plan (hourly report, ≥12 h reader) disagree. A **nightly** sweep is neither; if nightly is wanted, it is a change to `wi-edee77a7`'s directive cadence, not a new surface.
3. **The Emperor — the blast radius of deliverable #2:** whether the readers-only tool override becomes a general daemon-wide instance capability or stays sweep-local.
4. **Promotion of picks into `proposed_actions[]`** — deliberately out of this lane; D5.26 binds that array to an action/disposition contract and advice is not an action.

**UNVERIFIED (marked, not asserted):**
* the **readable/writable root** for the staged evidence file under the futurer's workspace guard (`daemon/tools/workspace_guard.py:32-70`) — the developer must confirm before staging anything;
* board item **`wi-728e3cd1`** ("the board is the home from 2026-12-20 21:45Z") — commission-provided; no DB access in this lane;
* **livez** `0.32.139` — commission-verified; this lane made no live contact;
* whether the spine's P5 writer will **filter** supplied keys by `RIDING_BLOCK_IDS` — today's `render()` ignores unknown keys silently; a future writer may not (`report_schema.py:371-383`);
* the **live** POK admission cap (default 2048, `:140`; family max 6, `:162`) — the enforced value is construction-time and may be overridden by a managed setting;
* the branch's test suite after the tuple edit — not run (fence: no pytest/builds in this lane);
* `phase5-plan.md:106` (D5.26) field list and `decisions.md:226` riding-block count word ("Four" vs five enumerated) — the enumeration wins (`phase2-plan.md:100`).

**Gaps:** none — all three fan-in nodes landed; no node was partial or double-failed.

---

## 14. AUDIT TRAIL

* v1 (superseded on the design, retained): `.agents/shared/planning/futurer-overnight-sweep/architecture-recommendation.md`
* evidence pack: `.agents/shared/planning/futurer-overnight-sweep/reconciliation-evidence.md`
* this document: `.agents/shared/planning/futurer-overnight-sweep/architecture-recommendation-v2.md`
