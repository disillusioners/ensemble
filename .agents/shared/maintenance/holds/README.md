# Hold-marker convention (tmp-unattended sweep)

A hold marker lives in THIS directory — never under /tmp and never under any sweep class root.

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

## Worked example

Marker file `.agents/shared/maintenance/holds/hold-investigation.txt`:

```
held path: /tmp/wt-base-c2
held until: 2027-01-15T00:00:00Z
cadence: weekly
```

Dry-run output includes `BLOCK reason=held-by-name` for `/tmp/wt-base-c2` and the hold count increments by 1.
