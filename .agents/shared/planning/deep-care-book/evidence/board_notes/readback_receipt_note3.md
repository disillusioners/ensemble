# READ-BACK RECEIPT — the THIRD Deep Care Book CHAPTERS board note (the correction of record)

**Lane:** fix-note3 · **Branch:** `feature/dcb-fix-note` · **Date (UTC):** 2027-01-02
**Live target:** PostgreSQL 18.4, host 10.44.0.2, port 5432, dbname `ensemble_prod`, user `ensemble`
**Write shape:** exactly ONE `INSERT` into `board_notes`; no `UPDATE`, no `DELETE`, `board_items` never touched.

This receipt covers the THIRD note only — the append-only correction note on item `wi-1ac6692c` (board_notes id **5197**). The FIRST two notes (ids 5182 and 5183, written by the `chapters-boardnotes` lane) are recorded in `readback_receipt.md` and were NOT edited; their unchanged-ness is re-measured below.

## THE VERDICT — EQUAL

| | THE CORRECTION NOTE (id 5197) |
|---|---|
| board item | `wi-1ac6692c` (the Emperor's chapter card) |
| `board_notes.id` returned | **5197** |
| `ts` (ONE fixed-width UTC ISO-8601, generated as `datetime.datetime.now(datetime.timezone.utc).isoformat()`) | `2027-01-02T14:32:35.882903+00:00` |
| `author_instance` | `2a9b10e8-140a-4f36-b636-2ed7ad2b4438` |
| `length(text)` (DB, characters) | 3931 |
| `octet_length(text)` (DB, bytes) | 3963 |
| DB sha256 (`encode(sha256(convert_to(text,'UTF8')),'hex')`) | `aebea5a944e3ca2f7b2d02cd5683e6b0eeba5ef87a991c4da01e7703525a610b` |
| locally computed sha256 (`hashlib.sha256(file_bytes).hexdigest()`) | `aebea5a944e3ca2f7b2d02cd5683e6b0eeba5ef87a991c4da01e7703525a610b` |
| **VERDICT** | **EQUAL** |
| body file path | `.agents/shared/planning/deep-care-book/evidence/board_notes/note2_wi-1ac6692c.md` |
| body file byte length (as written on disk) | 3963 |
| body file sha256 (as written on disk) | `aebea5a944e3ca2f7b2d02cd5683e6b0eeba5ef87a991c4da01e7703525a610b` |
| body file trailing newline | **NONE** (the file's last byte is `.`) |

The character count and the byte count differ because the body carries non-ASCII characters: 14 × `—` (U+2014, 3 bytes each ⇒ +2 bytes each = +28) and 4 × `§` (U+00A7, 2 bytes each ⇒ +1 byte each = +4) — 32 bytes of delta, 18 non-ASCII characters in total. The stored text is the exact file bytes decoded as UTF-8, with NO trailing newline added.

The `ts` was generated fresh and is NOT the earlier notes' `ts` (`2027-01-02T13:46:33.014990+00:00`) — measured, not asserted.

## THE EXACT SQL USED

Credential: read ONCE, in-process, from `/home/nea/agents-ensemble/.env` (`POSTGRES_PASSWORD=`), placed into the process environment (`PGPASSWORD`) and NEVER printed, never written to a file, never echoed. It never appears in this receipt.

Insert (parameter binding — the body is never interpolated into the statement):

```sql
INSERT INTO board_notes (item_id, ts, author_instance, text)
VALUES (%s, %s, %s, %s) RETURNING id
```

with `item_id` = `wi-1ac6692c`, `ts` = `2027-01-02T14:32:35.882903+00:00`, `author_instance` = `2a9b10e8-140a-4f36-b636-2ed7ad2b4438`, and `text` = the exact file bytes of the body decoded as UTF-8. `board_notes.id` is a SERIAL and was NOT supplied. One transaction, one commit. Exactly one INSERT was executed.

Read-back:

```sql
SELECT id, item_id, ts, author_instance, length(text), octet_length(text),
       encode(sha256(convert_to(text,'UTF8')),'hex')
FROM board_notes WHERE id = %s
```

Local expectation:

```python
hashlib.sha256(path.read_bytes()).hexdigest()
```

Commands run (the scripts lived in a `mktemp`-style scratch dir under `/tmp`, mode 700, outside the repo):

```
/home/nea/ensemble-src/.venv/bin/python3 insert_and_readback.py
/home/nea/ensemble-src/.venv/bin/python3 fence.py
/home/nea/ensemble-src/.venv/bin/python3 verify_unchanged.py
```

## THE FENCE, AS MEASURED AFTER THE WRITE

* **Exactly ONE new note by this author_instance.** `SELECT count(*) FROM board_notes WHERE author_instance = '2a9b10e8-140a-4f36-b636-2ed7ad2b4438'` → **3** (ids 5182, 5183, **5197**) — was 2 before this write, and the delta is exactly this lane's single insert.
* **Notes 5182 and 5183 are UNCHANGED** — re-read field by field against the values recorded in `readback_receipt.md`, ALL SIX FIELDS (item_id, ts, author_instance, length(text), octet_length(text), sha256) SAME for both:
  * note **5182** — `wi-1ac6692c`, ts `2027-01-02T13:46:33.014990+00:00`, author `2a9b10e8-140a-4f36-b636-2ed7ad2b4438`, length **3775**, octet_length **3799**, sha256 **`9fe7982b912f39c5bcfde7d32e105d376e47b34d66cc6c4e62c6226795154639`** ⇒ **UNCHANGED**.
  * note **5183** — `wi-9815d663`, ts `2027-01-02T13:46:33.014990+00:00`, author `2a9b10e8-140a-4f36-b636-2ed7ad2b4438`, length **1969**, octet_length **1977**, sha256 **`e44707f4d51fd35700d6544ba43a802256c5181d7f6a05d286bb688cba0ed984`** ⇒ **UNCHANGED**.
* **`board_items` UNCHANGED** — re-read after the write:
  * `wi-1ac6692c` — updated_at `2027-01-02T13:05:13.115139+00:00` (unchanged), status `todo` (unchanged), title unchanged: `DEEP CARE BOOK — CHAPTERS: human-created only, each with a begin version and an end version (the "what did we do in this chapter" question)`.
  * `wi-9815d663` — updated_at `2027-01-01T03:11:45.721144+00:00` (unchanged), status `todo` (unchanged), title unchanged: `THE DEEP CARE BOOK — the Empress's own record (history · decisions · problems) — new tables, flag-gated, ships in v0.33.7`.
  * No title edit, no body edit, no status change, no tag change.
* **Per-card note counts** — `wi-1ac6692c` = **2** (was 1), `wi-9815d663` = **13** (unchanged).
* **TRIGGER CENSUS ON `board_notes` — CORRECTED AGAINST THE EARLIER RECEIPT.** `SELECT count(*) FROM pg_trigger WHERE tgrelid = 'board_notes'::regclass` → **2** rows, NOT zero as `readback_receipt.md` states. Both are **INTERNAL** PostgreSQL FK constraint triggers, `internal = true`, and there are **0 non-internal (user) triggers**: `RI_ConstraintTrigger_c_957880` (`AFTER INSERT ON public.board_notes FROM board_items … RI_FKey_check_ins`) and `RI_ConstraintTrigger_c_957881` (`AFTER UPDATE ON public.board_notes FROM board_items … RI_FKey_check_upd`). They ENFORCE `board_notes.item_id → board_items.id`; they do NOT write to `board_items`. The load-bearing evidence that `board_items` was untouched is the unchanged `updated_at` / `status` / `title` on BOTH rows, measured above. (The earlier receipt's "zero rows" statement is imprecise and is corrected here.)
* **The house's board render cap** `MAX_NOTE_TEXT_BYTES = 4 * 1024` (verified at the pinned tip `f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56`, `daemon/services/board_view_service.py:109`): the body is **3963 bytes**, under the cap with **133 bytes** of headroom, so the note is NOT truncated in the board view.
* **The house's correction-of-record convention was honoured:** card titles and bodies are create-only, so the correction of note 5182's factual misstatement is recorded as an APPENDED NOTE, never as an edit to note 5182 (which remains byte-identical).

## WHAT THE NOTE CARRIES

* **(i) THE JOURNAL CORRECTION** — the LIVE install's journal `/home/nea/agents-ensemble/releases/state.json` is the AUTHORITATIVE one (`current` `v0.33.17`, `previous` `v0.33.16`, 175 history entries, last a `history_rotated` at `2027-01-02T13:02:27Z`, archive under `releases/journal-history/`, reason a byte ceiling of 65536); the SOURCE-CHECKOUT copy `/home/nea/ensemble-src/releases/state.json` is the STALE one (`current` null, `previous` null, 3 history entries, last 2026-12-23 `staged`, one release directory `v0.32.140`). Note 5182's parenthetical inverted this; the new note is the correction of record. The consequence is stated plainly: the release journal is NOT stale — it is the authority on what is PROMOTED, and the tree's version constant (`0.33.20`) runs AHEAD of it BY DESIGN because the v0.33.20 cut is STAGED but NOT PROMOTED; the hazard is PATH SELECTION, and the checkout copy yields a WRONG ANSWER, not a missing one.
* **(ii) THE CRITERION-(2) SPLIT** — the BOOK HALF (a query BY CHAPTER returns the BOOK SPAN: the book's own entries, decisions and problems inside `[opened_at, closed_at]`, with NO new column on the book's tables) is the book's product and IS answered; the CHANGE-LIST HALF (the work between `begin_version` and `end_version`) is NOT the book's product — the book stores the two version ANCHORS and its read response carries a `change_span` member holding those anchors plus a DERIVED resolution POINTER to the per-version `CHANGELOG.md` section range (`## [v<begin_version>]` .. `## [v<end_version>]`) and the git tag range (`v<begin_version>..v<end_version>`), and the book does NOT assemble the list. The NAMED owner of the between-versions list is THE RELEASE LANE (the release-cut / promote lane), recorded as the NAMED FOLLOW-UP COMMISSION **"FOLLOW-UP COMMISSION — THE BETWEEN-VERSIONS CHANGE LIST (owner: the release lane)"**. The split is stated as A DECISION OF RECORD, not an oversight.
