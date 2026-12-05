SONIC-MODULE-BRIEF — pinned-net-shapes            (FROZEN [sonic-module-brief-v2])

TASK
Close the coverage hole in the credential-literal scan gate's SECOND net — the
PINNED-DIGEST check (`password_candidates()` → `find_pinned_credential_hits()` →
`scan_tree().pinned_hits`). It must catch a pinned credential in NINE enumerated
shapes through the REAL `scan_tree()` path. On the base it catches 4 of 9. The
MAIN (token) net must not change behaviour. Two registry/doc surfaces are updated
so they tell the truth about the nine shapes.

FILES (exact, disjoint — touch NOTHING else)
  1. tests/unit/test_credential_literal_scan.py
       ONLY: the pinned-net section (from the "PINNED known-credential check"
       banner at ~line 558 to `scan_tree_for_pinned_credentials`), the module
       docstring's pinned-net paragraphs (~lines 66–94), and the TestGate3 class.
       Do NOT modify `classify`, `line_facts`, `_governor`, `scan_text`,
       `scan_tree`'s token branch, TOKEN*, RE_DSN_TAIL, RE_USER_PAIR, the
       (F1)/(F2)/(S1)/(S2)/(S3) rules, TestGate1 or TestGate2.
  2. .agents/tester/PACKS.md — ONLY the block between
       `<!-- credential-literal-scan-gate-pack-registration-20261205-begin -->`
       and `<!-- credential-literal-scan-gate-pack-registration-20261205-end -->`
       (~lines 6317–6327). No other row.
  3. test/packs/credential_literal_scan_test.sh — ONLY the header comment block
       (lines 1–40). No logic change.

WORKTREE: /home/nea/ensemble-src-wt-sweep-pinned-net-shapes
BRANCH:   sonic/sweep-pinned-net-shapes
BASE:     d1abc55394d12ae6eb7ce1663e3fe8e7c244391b   (= origin/latest at dispatch)
MERGE ORDER: slot 1 — the only module.
REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape.
PYTHON: /home/nea/ensemble-src/.venv/bin/python   (the worktree has NO .venv)

──────────────────────────────────────────────────────────────────────────────
VERIFIED DIAGNOSIS  (replicated by sonic-developer on this exact base with a
SYNTHETIC 29-char value and an injected digest; the live credential was never
read. Line numbers are base line numbers.)

The two admission pre-filters used ONLY by the pinned net —
`file_may_carry_a_credential(text)` (line 678) and
`line_may_carry_a_credential(low_line)` (line 692) — admit on (a) a credential
keyword or (b) a KNOWN_USER_NAMES + "/" signature. A DSN carries neither, so:

  D1  a file whose only credential-ish content is a DSN is never scanned;
  D2  a DSN-only LINE is skipped even inside an admitted file (file has
      `password = "x"` on one line, the DSN on the next → MISSED);
  D3  the scheme-less userinfo `user:VALUE@host` has NO shape in RE_SLOT at all
      (the scheme-full `://user:VALUE@` shape EXISTS — `uri-userinfo` — and is
      value-anchored; only D1/D2 keep it from firing);
  D4  branch (b) of `line_candidates` (credential-governed slots) never trims
      SHAPE punctuation: `connect(password=VALUE)` harvests `VALUE)`, and
      `export PGPASSWORD=VALUE;` harvests `VALUE;` → wrong digest → MISSED;
  D5  a URL query value carries its separators: `?password=VALUE&mode=x`
      harvests `VALUE&mode=x` (and `VALUE#frag`) → wrong digest → MISSED.

Measured on the base with the synthetic value — 4/9 caught:
  1 plain-assignment            CAUGHT      6 env-var-read              CAUGHT
  2 dict-key                    CAUGHT      7 scheme-FULL-dsn           MISSED (D1+D2)
  3 url-query-param             MISSED (D5) 8 scheme-LESS-dsn           MISSED (D3+D1)
  4 bare-kwarg                  MISSED (D4) 9 keyword-elsewhere + DSN   MISSED (D2)
  5 env-style                   CAUGHT         on another line
The five env-var forms (environ.get / getenv / setdefault / environ[..]= / dict)
are ALL caught (two of them incidentally via the credential-headed prose shape)
— do not spend effort there; the control proves it.

The MAIN net already classifies all four DSN/query/kwarg shapes as PASSWORD
(verified) — it is correct and must stay byte-identical in behaviour.

WHY WIDENING IS SAFE: the pinned net only REDs when a candidate's sha256 equals
a pinned digest. More candidate positions / more candidate VARIANTS can never
invent a finding — they only widen the net for the exact pinned value. Use that
freedom: admit generously, but keep it a CREDENTIAL-POSITION admission (never
"scan everything"), so the per-file cost stays bounded.

──────────────────────────────────────────────────────────────────────────────
THE FIX  (implement in this order; each step keeps the gate green)

STEP 0 — THE CONTROL FIRST (the RED proof). Before changing any detection logic:
  • Add the module constant PINNED_NET_SHAPES (below) and the nine-shape
    control test (below). Run the gate. RECORD VERBATIM the `missing` list the
    control prints — expected exactly five names:
      url-query-param, bare-kwarg, scheme-full-dsn, scheme-less-dsn,
      keyword-elsewhere-dsn-on-other-lines
    That recorded failure is the proof the control is not vacuous.

STEP 1 — the scheme-less userinfo shape (D3). Next to RE_VALUE_USER_PAIR:
    # (S4) a SCHEME-LESS userinfo password slot: ``user:VALUE@host`` — the
    # main detector's (F2) rule (a userinfo COLON left of the value, then
    # ``@``). The user segment is GENERIC (the main detector does not restrict
    # it to KNOWN_USER_NAMES); the lookbehind excludes ``/`` so a scheme-full
    # DSN's userinfo is harvested once by `uri-userinfo`, not twice.
    RE_VALUE_USERINFO = re.compile(
        r"(?<![A-Za-z0-9_./-])(?P<user>[A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*"
        r"(?P<pw>[^\s:/@'\"`]+)@"
    )
  In `line_candidates`, add branch (e): for every match, value =
  _clean_value(group("pw")); emit the value AND its _trim_value_edges variant
  (when different), reason "userinfo-password (scheme-less user:VALUE@host —
  the password slot)".

STEP 2 — admission by SHAPE at BOTH layers (D1, D2). In BOTH
`file_may_carry_a_credential` and `line_may_carry_a_credential`, keep the
existing keyword / user-slash checks and ADD, as a disjunction:
    ("://" in s and "@" in s)                      # a scheme-full userinfo slot
    or ("@" in s and RE_VALUE_USERINFO.search(s))  # a scheme-less userinfo slot
  (`s` = the lowercased text / line). Cheap substring checks first; the regex
  only runs when "@" is present. Update both docstrings to say a DSN-userinfo
  slot is a credential position BY CONSTRUCTION and is admitted on its shape,
  never gated on a credential word.

STEP 3 — value VARIANTS for credential-governed slots (D4, D5). Add ONE helper:
    def _value_variants(value: str) -> list[str]:
        """The value AND the bare forms a shape may bury it in: URL
        separators (& #) cut, then edge punctuation trimmed. NEVER removes the
        raw value — a variant is an ADDITIONAL candidate (superset-safe)."""
  Returns the ordered, de-duplicated [raw, url_cut, trimmed(url_cut)] (and
  trimmed(raw) if it differs). Use it in branch (b) of `line_candidates` (and
  you may use it in (a)/(c)/(e) for uniformity). Never drop a candidate the
  base code already produced.

STEP 4 — extend the agreement control. In
`test_the_digest_extractor_and_the_detector_agree_on_the_password_shapes` add
these four lines (TOKEN, not the pinned value — proves it for an ARBITRARY
value; the main detector classifies all four PASSWORD on the base):
    'ENGINE_URL = "postgresql://ensemble:' + TOKEN + '@localhost:5432/ensemble_test"',
    'ENGINE_URL = "ensemble:' + TOKEN + '@localhost:5432/ensemble_test"',
    'url = "https://db.example.com/login?password=' + TOKEN + '&mode=x"',
    'connect(host="h", password=' + TOKEN + ')',

STEP 5 — docstrings tell the truth (acceptance 3). Rewrite the module
docstring's "WHAT 'A PASSWORD POSITION' MEANS FOR THE DIGEST CHECK" paragraphs
(~lines 74–94) and `password_candidates`'s docstring (~780–796) so that they:
  (i)   ENUMERATE the nine shapes BY NAME (the PINNED_NET_SHAPES names);
  (ii)  state the admission rule: a DSN-userinfo slot is admitted on its
        SHAPE at both the file and the line layer — never on a credential word;
  (iii) state the variant rule: a credential-governed value is ALSO hashed
        with its URL separators cut and its edge punctuation trimmed;
  (iv)  state the KNOWN LIMIT honestly: a value containing `@`, `/` or `:` INSIDE
        a URI userinfo is truncated at the first such character — the main
        net's malformed-userinfo rule is the only cover for that class;
        disclosed, not fixed here;
  (v)   keep the "strict SUPERSET of the main detector's positions" sentence
        only if it is still literally true for every shape (it is, with (iv)
        stated alongside).
  Delete or rewrite ANY sentence that would still over-claim. Record the exact
  before → after sentences in your report.

STEP 6 — PINNED_NET_SHAPES + the nine-shape control (acceptance 1). Put the
list where the gate can pin it (near PINNED_CREDENTIAL_SHA256):

    # ── the NINE password-position shapes the PINNED net is contracted to
    # catch. The gate PINS this list: the handoff enumerates these names and
    # this control fails if any one of them stops being harvested through the
    # real scan_tree() path. ``{v}`` is the credential VALUE slot.
    PINNED_NET_SHAPES: tuple[tuple[str, str], ...] = (
        ("plain-assignment",       'PG_TEST_PASSWORD = "{v}"\n'),
        ("dict-key",               'cfg = {"password": "{v}"}\n'),
        ("url-query-param",        'url = "https://db.example.com/login?password={v}&mode=x"\n'),
        ("bare-kwarg",             'connect(host="h", password={v})\n'),
        ("env-style",              'POSTGRES_PASSWORD={v}\n'),
        ("env-var-read",           'pw = os.environ.get("PG_TEST_PASSWORD", "{v}")\n'),
        ("scheme-full-dsn",        'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'),
        ("scheme-less-dsn",        'ENGINE_URL = "ensemble:{v}@localhost:5432/ensemble_test"\n'),
        ("keyword-elsewhere-dsn-on-other-lines",
         'password = "placeholder-not-a-credential"\n'
         'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'
         'REPLICA_URL = "ensemble:{v}@replica:5432/ensemble_test"\n'),
    )

  The control (in TestGate3) — through the REAL scan_tree(), both admission
  layers included:
    • secret = "SYNTH-" + "nine-shape-control-7d2e90"   (NOT the live value)
      digest = digest_of(secret)
    • write one file per shape into tmp_path, body.replace("{v}", secret);
      keep (name, rel) pairs
    • me = sys.modules[__name__]; capture real_pin = me.PINNED_CREDENTIAL_SHA256
    • monkeypatch.setattr(me, "REPO_ROOT", tmp_path)
      monkeypatch.setattr(me, "tracked_files", lambda: [rel for _n, rel in pairs])
      monkeypatch.setattr(me, "PINNED_CREDENTIAL_SHA256", (digest,))
      monkeypatch.setattr(me, "_TREE_SCAN", None)
    • hits = scan_tree().pinned_hits
      assert EVERY shape's file has ≥1 hit (collect `missing` by NAME and put it
      in the assertion message — this is the RED-proof list);
      assert every reported digest == digest;
      assert scheme-full's reason starts with "uri-userinfo" and scheme-less's
      with "userinfo-password";
      assert the keyword-elsewhere file has ≥2 hits (BOTH DSN lines harvested —
      this is the case that defeats an admission-only-at-file-level fix).
    • NEGATIVE (the widened admission invents nothing): set the pin back to
      real_pin, reset _TREE_SCAN, rescan the SAME nine files → assert 0 hits.

STEP 7 — PACKS.md row (acceptance 2). Inside the marker block only:
  • the "What this block registers" paragraph: add that the PINNED net admits
    DSN-userinfo slots by SHAPE (both layers), harvests the scheme-less
    `user:VALUE@host` slot, hashes URL-separator/edge-punctuation variants, and
    is pinned to the NINE enumerated shapes;
  • the row's date column → `2026-12-05 @ sonic/sweep-pinned-net-shapes
    (commission pinned-net-dsn-coverage; base d1abc5539, N nodes)`;
  • the status column → `all N` nodes PASS; name the nine-shape control (each
    shape MUST be caught through the real scan_tree() path) and its negative;
    keep the "was 22" history; re-measure and restate the tree census numbers
    you actually observe (tracked files / occurrences / db-name / prose).
    N = the node count you MEASURE (say it).

STEP 8 — pack header. Lines 14–22 of credential_literal_scan_test.sh: add the
nine-shape control + negative to the "controls" list. No logic change.

──────────────────────────────────────────────────────────────────────────────
FENCES
  • NEVER read, print, echo, hash-compare or write the live credential. Use ONLY
    the synthetic value + injected digest. PINNED_CREDENTIAL_SHA256's VALUE is
    never changed. No file under /home/nea/agents-ensemble/. Nothing in daemon/.
  • The MAIN (token) net's behaviour is UNCHANGED. Prove it: the tree census is
    byte-identical before/after — PASSWORD hits 0 in 0 files; occurrences 1,839
    (1,276 db-name / 563 prose) at base d1abc5539 — report all numbers.
  • Admission stays a CREDENTIAL-POSITION admission (never "scan everything").
    Report the file-filter's admitted-file count before/after (base: 12,781 of
    18,080) and the gate's wall time before/after (base ≈ 40–50 s). Target:
    ≤ +15% wall time. If exceeded, tighten the substring pre-checks — never the
    detection.
  • No `git add -A` — `git add` the three paths only. No `git stash`. No history
    rewrite. Commit on the module branch only; NEVER push; never merge.
  • No contiguous raw dev-token literal in your diff; the gate's own source
    still carries none (test_the_gate_itself_carries_no_contiguous_token green).
  • Stored experience (you cannot query the knowledge base): (1) a hand-built
    census is NOT a gate — the gate's verdict is the deliverable; (2) every
    gate fix ships with a positive control that proves RED on that exact shape;
    (3) pin the digest, never the value; (4) the live credential was found in
    EVIDENCE and DOCS, not only code — the net must cover every tracked file.

VERIFY (all with the canonical interpreter, from the worktree)
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_credential_literal_scan.py \
      --override-ini="addopts=" -p no:cacheprovider -q            → all green; note "N passed"
  PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash test/packs/credential_literal_scan_test.sh
                                                                   → RESULT: PASS
  T="ensemble_""dev"; git grep -n "$T" -- <your 3 files>  → exit 1 (no raw literal)

REPORT MUST CARRY
  branch tip sha · files changed + numstat · the VERBATIM pre-fix `missing`
  list (STEP 0) · post-fix 9/9 result · the NEW node count · tree census
  before/after (PASSWORD / occurrences / db-name / prose) · files-admitted
  before/after · wall time before/after · pack RESULT line · the exact
  docstring sentences rewritten (before → after) · the KNOWN LIMIT as stated ·
  anything left undone or any judgement call.
