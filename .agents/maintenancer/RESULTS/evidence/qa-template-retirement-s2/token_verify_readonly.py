#!/usr/bin/env python3
"""C4 read-only page-bytes + token-verification probe.

READ-ONLY. Session set read-only before any SELECT. Secrets stay IN-PROCESS:
the row's write_token_hash and the page token live only in local variables;
only BOOLEANS, counts and an integer token length are printed.
"""
import hashlib
import hmac
import os
import re
import sys

ENV_PATH = "/home/nea/agents-ensemble/.env"
REPORTS_ROOT = "/home/nea/agents-ensemble/data/reports"

# The DESIGN's anchored regex (S2-design.md D4.2 step 1), verbatim.
TEMPLATE_IDENTITY_RE = re.compile(
    rb'const VIEW_ID = "([0-9a-f]{32})";\n  const TOKEN = "([A-Za-z0-9_-]{43})";'
)

SHELL_MARKER = b'name="ensemble-view" content="spa-shell"'
NONCE_PLACEHOLDER = b"__CSP_NONCE__"
ORIGIN_PLACEHOLDER = b"__VIEWS_ORIGIN__"


def load_pg_env(path):
    want = {"POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
            "POSTGRES_USER", "POSTGRES_PASSWORD"}
    out = {}
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            if k in want:
                out[k] = v.strip().strip('"').strip("'")
    return out


def main():
    import psycopg

    env = load_pg_env(ENV_PATH)
    conn = psycopg.connect(
        host=env["POSTGRES_HOST"],
        port=int(env.get("POSTGRES_PORT") or 5432),
        dbname=env["POSTGRES_DB"],
        user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET default_transaction_read_only = on;")
            cur.execute("SHOW default_transaction_read_only;")
            print("read_only:", cur.fetchone()[0])
            cur.execute(
                "SELECT id, root_name, rel_path, write_token_hash "
                "FROM live_view_interactive_views ORDER BY created_at;"
            )
            rows = cur.fetchall()

        print("id8|rel_path|class|answers|regex_matches|id_match|token_verifies|token_len|marker_present|nonce_count|origin_count")
        for vid, root_name, rel_path, wt_hash in rows:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT count(*) FROM live_view_interactive_answers WHERE view_id = %s;",
                    (vid,),
                )
                answers = cur.fetchone()[0]
            page_path = os.path.join(REPORTS_ROOT, rel_path)
            if not os.path.isfile(page_path):
                print("|".join([vid[:8], rel_path, "NO_FILE", str(answers),
                                "-", "-", "-", "-", "-", "-", "-"]))
                continue
            with open(page_path, "rb") as fh:  # read-only open
                page = fh.read()

            marker_present = SHELL_MARKER in page
            nonce_count = page.count(NONCE_PLACEHOLDER)
            origin_count = page.count(ORIGIN_PLACEHOLDER)

            if marker_present:
                # SHELL view: no token work.
                print("|".join([
                    vid[:8], rel_path, "shell", str(answers),
                    "-", "-", "-", "-",
                    "True", str(nonce_count), str(origin_count),
                ]))
                continue

            # TEMPLATE-era view.
            matches = list(TEMPLATE_IDENTITY_RE.finditer(page))
            n = len(matches)
            if n == 1:
                page_view_id = matches[0].group(1).decode("ascii")
                page_token = matches[0].group(2).decode("ascii")
                id_match = page_view_id == vid
                actual = hashlib.sha256(page_token.encode("utf-8")).hexdigest()
                try:
                    token_verifies = hmac.compare_digest(wt_hash, actual)
                except Exception:
                    token_verifies = False
                token_len = len(page_token)
                del page_token, actual
                print("|".join([
                    vid[:8], rel_path, "template", str(answers),
                    str(n), str(id_match), str(token_verifies), str(token_len),
                    "False", str(nonce_count), str(origin_count),
                ]))
            else:
                print("|".join([
                    vid[:8], rel_path, "template", str(answers),
                    str(n), "-", "-", "-",
                    "False", str(nonce_count), str(origin_count),
                ]))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
