-- SPEC FRAGMENT - NOT A MIGRATION - NEVER APPLIED STANDALONE
--
-- WHAT THIS FILE IS. The chapter table half of the Deep Care Book's SINGLE
-- migration file, split into TWO halves by the two half-markers below.
-- The UP-HALF statements go INSIDE the book's UP section, and the
-- DOWN-HALF statements go INSIDE the book's DOWN section (after the book's
-- other drops, child-before-parent). The implementation lane carries each
-- half into daemon/migrations/versions/<prefix>_create_deep_care_tables.sql
-- which is the book's ONE file and already carries deep_care_entries,
-- deep_care_decisions and deep_care_problems. The prefix is chosen by the
-- implementer at cut time and must be lexicographically after the
-- then-current maximum. Measured at the tip, the maximum migration prefix is
-- 20270102_120000_add_board_quick_ref_columns.sql
--
-- CARRY WARNING. Carrying this fragment VERBATIM without splitting at the
-- two half-markers WOULD put the DROP statements into the book's UP section,
-- which is wrong. Split at the markers and place each half per the rule above.
--
-- MARKER DESTINATIONS (read with the CARRY WARNING above). The UP-CONTRIBUTION marker
-- opens the UP-HALF whose CREATEs go INSIDE the book's UP section. The
-- DOWN-CONTRIBUTION marker opens the DOWN-HALF whose DROPs go INSIDE the book's
-- DOWN section after the book's other drops (child-before-parent). The two marker
-- names map one-to-one onto those two destinations, so the fragment still says
-- EXACTLY where each half lands.
--
-- WHY IT IS A FRAGMENT AND NOT A FILE. The book has no live tables yet, so
-- the chapter table must exist in the book's FIRST migration. A second
-- migration file retrofitted for a table the book never shipped would be a
-- contract-phase migration for a table that was always meant to be there.
--
-- HOUSE RULES HONOURED BY THIS BLOCK
--   every string column is TEXT and never VARCHAR
--   the id is TEXT NOT NULL PRIMARY KEY
--   timestamps are TEXT ISO-8601 in the shape the house's now_utc_iso
--   producer returns, that is UTC with a plus-zero-zero offset and
--   microsecond precision, so the lexicographic order is chronological
--   every CREATE carries IF NOT EXISTS
--   no comment line below contains a semicolon - the runner splits the file
--   on semicolons and only full-line comment lines are stripped first, so an
--   inline comment carrying a semicolon would corrupt the split
--   the index names are byte-identical to the SQLModel table args the
--   implementation lane writes for the model class in
--   daemon/models/deep_care.py
--
-- COLUMNS - each justified against the ratified plan's section 6(j)
--   id             TEXT NOT NULL PRIMARY KEY  the chapter id
--   name           TEXT NOT NULL             the human's label, deliberately not unique
--   begin_version  TEXT NOT NULL             server-stamped running release version at open
--   end_version    TEXT                       server-stamped running release version at close, NULL while the chapter is open
--   opened_at      TEXT NOT NULL             server clock at open
--   opened_by      TEXT NOT NULL             the human principal, server-stamped, never a client argument
--   closed_at      TEXT                          server clock at close
--   closed_by      TEXT                          the human principal, server-stamped, never a client argument
--
-- THE ONE PERMITTED MUTATION. A chapter row is INSERTED once at open and
-- UPDATED once at close, and the close writes only end_version, closed_at and
-- closed_by. There is no other update path and no delete path anywhere. This
-- is the same shape as the book's own problems table, whose close_problem
-- transition is the book's single permitted mutation.
--
-- NO STATUS COLUMN ON PURPOSE. A chapter is open exactly when end_version is
-- NULL, so a status column would duplicate a fact the row already carries.

-- ==== UP-CONTRIBUTION ====

CREATE TABLE IF NOT EXISTS deep_care_chapters (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    begin_version TEXT NOT NULL,
    end_version TEXT,
    opened_at TEXT NOT NULL,
    opened_by TEXT NOT NULL,
    closed_at TEXT,
    closed_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_name ON deep_care_chapters (name);
CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_opened_at ON deep_care_chapters (opened_at);
CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_begin_version ON deep_care_chapters (begin_version);

-- ==== DOWN-CONTRIBUTION ====

DROP INDEX IF EXISTS idx_deep_care_chapters_begin_version;
DROP INDEX IF EXISTS idx_deep_care_chapters_opened_at;
DROP INDEX IF EXISTS idx_deep_care_chapters_name;
DROP TABLE IF EXISTS deep_care_chapters;
