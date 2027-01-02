# Hold-marker convention (tmp-unattended sweep)

A hold marker lives in THIS directory — never under /tmp and never under any sweep class root.

## Marker eligibility (read this first)

A marker MUST be an explicit, non-documentation file: `README*` and any `*.md`
file in this directory are IGNORED by the sweeper and can never assert a hold.

The structured form is REQUIRED: a line `path: <absolute path>` (or
`path=<absolute path>`), optionally prefixed with `held ` (e.g. `held path: ...`).
A bare path mentioned in prose does NOT hold anything.

Passing a `.md` file explicitly via `--hold-file` is REFUSED (rc 2) rather than
silently ignored.

The examples below are ILLUSTRATIONS inside documentation and therefore inert —
they describe the convention; they assert no hold.

## Format

A marker file's content names:
- the held tree's absolute path;
- `held until <timestamp>`;
- a cadence line.

Example marker (file: `.agents/shared/maintenance/holds/hold-example.txt`):

```
held path: /tmp/some-investigation-tree
held until: 2026-12-31T00:00:00Z
cadence: weekly
```

## Behaviour

- A marker whose content names a candidate blocks it with `BLOCK reason=held-by-name`.
- The dry-run reports the hold count.
- An absent directory means zero holds (not an error).

## Worked example (illustration only — inert)

The block below is documentation; it asserts NO hold.

Marker file `.agents/shared/maintenance/holds/hold-investigation.txt`:

```
held path: /tmp/wt-base-c2
held until: 2027-01-15T00:00:00Z
cadence: weekly
```

Dry-run output includes `BLOCK reason=held-by-name` for `/tmp/wt-base-c2` and the hold count increments by 1.

## Durable home

The standing reclaim hold lives in this directory as a marker file (the marker file is the only release); the sweeper reads it as a first-class input and a candidate named by it is never reclaimable.
