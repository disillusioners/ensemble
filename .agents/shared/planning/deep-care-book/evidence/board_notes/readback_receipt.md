# READ-BACK RECEIPT — the two Deep Care Book CHAPTERS board notes

**Lane:** chapters-boardnotes · **Branch:** `feature/dcb-ch-boardnotes` · **Date (UTC):** 2027-01-02
**Live target:** PostgreSQL 18.4, host 10.44.0.2, port 5432, dbname `ensemble_prod`, user `ensemble`
**Write shape:** exactly TWO `INSERT` statements into `board_notes`; no `UPDATE`, no `DELETE`, `board_items` never touched.

## THE VERDICT — both EQUAL

| | NOTE A | NOTE B |
|---|---|---|
| board item | `wi-1ac6692c` (the Emperor's chapter card) | `wi-9815d663` (the book's plan card) |
| `board_notes.id` returned | **5182** | **5183** |
| `ts` (ONE fixed-width UTC ISO-8601, same for both) | `2027-01-02T13:46:33.014990+00:00` | `2027-01-02T13:46:33.014990+00:00` |
| `author_instance` | `2a9b10e8-140a-4f36-b636-2ed7ad2b4438` | `2a9b10e8-140a-4f36-b636-2ed7ad2b4438` |
| `length(text)` (DB, characters) | 3775 | 1969 |
| `octet_length(text)` (DB, bytes) | 3799 | 1977 |
| DB sha256 (`encode(sha256(convert_to(text,'UTF8')),'hex')`) | `9fe7982b912f39c5bcfde7d32e105d376e47b34d66cc6c4e62c6226795154639` | `e44707f4d51fd35700d6544ba43a802256c5181d7f6a05d286bb688cba0ed984` |
| locally computed sha256 (`hashlib.sha256(file_bytes).hexdigest()`) | `9fe7982b912f39c5bcfde7d32e105d376e47b34d66cc6c4e62c6226795154639` | `e44707f4d51fd35700d6544ba43a802256c5181d7f6a05d286bb688cba0ed984` |
| **VERDICT** | **EQUAL** | **EQUAL** |
| body file path | `.agents/shared/planning/deep-care-book/evidence/board_notes/note_wi-1ac6692c.md` | `.agents/shared/planning/deep-care-book/evidence/board_notes/note_wi-9815d663.md` |
| body file byte length (as written on disk) | 3799 | 1977 |
| body file sha256 (as written on disk) | `9fe7982b912f39c5bcfde7d32e105d376e47b34d66cc6c4e62c6226795154639` | `e44707f4d51fd35700d6544ba43a802256c5181d7f6a05d286bb688cba0ed984` |

The character count and the byte count differ because each body carries `⇒` (U+21D2): 12 occurrences in note A, 4 in note B. The stored text is the exact file bytes decoded as UTF-8, with NO trailing newline added.

## THE EXACT CODE USED

Credential: read ONCE in-process from `/home/nea/agents-ensemble/.env` (`POSTGRES_PASSWORD=`), placed into `os.environ["PGPASSWORD"]`, and NEVER printed, never written to a file, never echoed. It never appears in this receipt.

Insert (parameter binding — the body is never interpolated into the statement):

```sql
INSERT INTO board_notes (item_id, ts, author_instance, text)
VALUES (%s, %s, %s, %s) RETURNING id
```

with, for both rows, the SAME `ts` string `2027-01-02T13:46:33.014990+00:00`
(generated as `datetime.datetime.now(datetime.timezone.utc).isoformat()`), the SAME
`author_instance` `2a9b10e8-140a-4f36-b636-2ed7ad2b4438`, the `item_id` of the note, and the
exact file bytes of the note body decoded as UTF-8. `board_notes.id` is a SERIAL and was NOT
supplied. One transaction, one commit.

Read-back:

```sql
SELECT id, item_id, ts, author_instance, length(text), octet_length(text),
       encode(sha256(convert_to(text, 'UTF8')), 'hex')
FROM board_notes WHERE id = %s
```

Local expectation:

```python
hashlib.sha256(path.read_bytes()).hexdigest()
```

Commands run (the scripts lived in a `mktemp -d` scratch dir under `/tmp`):

```
/home/nea/ensemble-src/.venv/bin/python3 insert_and_readback.py
```

## THE FENCE, AS MEASURED AFTER THE WRITE

* Exactly TWO inserts into `board_notes`; `board_notes` carries no trigger (measured: `pg_trigger` on `board_notes` returns zero rows), so no `board_items` row was touched as a side effect.
* `board_items` re-read after the write: `wi-9815d663` → status `todo`, `updated_at 2027-01-01T03:11:45.721144+00:00` (unchanged); `wi-1ac6692c` → status `todo`, `updated_at 2027-01-02T13:05:13.115139+00:00` (unchanged). No title edit, no body edit, no status change, no tag change.
* `SELECT count(*) FROM board_notes WHERE author_instance = '2a9b10e8-140a-4f36-b636-2ed7ad2b4438'` → **2** (ids 5182, 5183) — this lane added no other note anywhere.
* Note count on the two cards: 12 → 14 (the two notes just written).
* The house's correction-of-record convention was honoured: card titles and bodies are create-only, so the amendment is recorded as an APPENDED NOTE, not as a card edit.
* Board render cap `MAX_NOTE_TEXT_BYTES = 4 * 1024` (`daemon/services/board_view_service.py:109`): both bodies are under it (3799 and 1977 bytes), so neither note is truncated in the board view.
