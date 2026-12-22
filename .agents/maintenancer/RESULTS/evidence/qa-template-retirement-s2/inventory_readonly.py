#!/usr/bin/env python3
"""C4 read-only inventory of live_view_interactive_* in the live main DB.

READ-ONLY: the session is set to read-only before any SELECT. Prints only
8-char id prefixes, rel_path, timestamps, class-indicator columns and
counts. NEVER selects/prints write_token_hash, tokens or page bytes.
"""
import os
import re
import sys

ENV_PATH = "/home/nea/agents-ensemble/.env"


def load_pg_env(path):
    """Parse only the POSTGRES_* keys out of the .env, in-process."""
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
                v = v.strip().strip('"').strip("'")
                out[k] = v
    return out


def main():
    import psycopg

    env = load_pg_env(ENV_PATH)
    missing = {"POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER",
               "POSTGRES_PASSWORD"} - set(env)
    if missing:
        print("MISSING_KEYS:", sorted(missing))
        return 2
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
            # HARD RULE 1: read-only session before any SELECT.
            cur.execute("SET default_transaction_read_only = on;")
            cur.execute("SHOW default_transaction_read_only;")
            print("read_only:", cur.fetchone()[0])
            cur.execute("SELECT current_database(), current_user;")
            db, user = cur.fetchone()
            print("db/user:", db, "/", user)

            # Does the renderer column exist yet (S2 adds it)?
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'live_view_interactive_views' "
                "ORDER BY ordinal_position;"
            )
            cols = [r[0] for r in cur.fetchall()]
            print("views_columns:", ",".join(cols))
            has_renderer = "renderer" in cols

            renderer_expr = "v.renderer" if has_renderer else "NULL::text"
            sql = (
                "SELECT left(v.id,8), v.rel_path, v.created_at, v.notified_at, "
                f"{renderer_expr} AS renderer, "
                "(SELECT count(*) FROM live_view_interactive_questions q "
                "  WHERE q.view_id = v.id) AS questions, "
                "(SELECT count(*) FROM live_view_interactive_answers a "
                "  WHERE a.view_id = v.id) AS answers, "
                "(SELECT count(*) FROM live_view_interactive_commits c "
                "  WHERE c.view_id = v.id) AS commits, "
                "(SELECT max(c.answer_count) FROM live_view_interactive_commits c "
                "  WHERE c.view_id = v.id) AS last_commit_answer_count, "
                "(SELECT max(a.saved_at) FROM live_view_interactive_answers a "
                "  WHERE a.view_id = v.id) AS max_answer_saved_at "
                "FROM live_view_interactive_views v ORDER BY v.created_at;"
            )
            print("SQL:", " ".join(sql.split()))
            cur.execute(sql)
            rows = cur.fetchall()
            print("total_views:", len(rows))
            print("id8|rel_path|created_at|notified_at|renderer|questions|answers|commits|last_commit_answer_count|max_answer_saved_at")
            for r in rows:
                print("|".join("" if x is None else str(x) for x in r))

            # Duplicate rel_path groups (the C7 orphan pair).
            cur.execute(
                "SELECT rel_path, count(*), string_agg(left(id,8), ',') "
                "FROM live_view_interactive_views GROUP BY rel_path "
                "HAVING count(*) > 1;"
            )
            dups = cur.fetchall()
            print("dup_rel_paths:", len(dups))
            for d in dups:
                print("dup:", d[0], "n=", d[1], "ids=", d[2])
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
