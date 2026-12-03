-- Migration: 20261203_000000_add_room_tags_and_chatroom_system_kind
-- Created: 2026-12-03
-- PRECONDITION: sqlite>=3.35.0
-- Adds two nullable columns: room_messages.tags (JSON) and chatrooms.system_kind (TEXT).
-- Rollback: both columns are removed live on both drivers, gated by the precondition above; additive-only, no data rewrite.

-- UP
ALTER TABLE room_messages ADD COLUMN tags JSON;
ALTER TABLE chatrooms ADD COLUMN system_kind TEXT;

-- DOWN
ALTER TABLE room_messages DROP COLUMN tags;
ALTER TABLE chatrooms DROP COLUMN system_kind;