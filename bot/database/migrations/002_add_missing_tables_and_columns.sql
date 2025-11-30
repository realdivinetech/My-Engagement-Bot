-- 002_add_missing_tables_and_columns.sql
-- This migration adds tables and columns that were previously created dynamically in the code.

-- Create warnings table
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    tg_id INTEGER,
    reason TEXT,
    timestamp TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Create xid_map table and add pending_x column
CREATE TABLE IF NOT EXISTS xid_map (
    tg_id INTEGER PRIMARY KEY,
    tg_username TEXT,
    x_username TEXT,
    pending_x TEXT
);

-- Create done table
CREATE TABLE IF NOT EXISTS done (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER,
    chat_id INTEGER,
    tg_id INTEGER,
    tg_username TEXT,
    timestamp TEXT,
    UNIQUE(session_id, chat_id, tg_id)
);

-- Create bot_config table
CREATE TABLE IF NOT EXISTS bot_config (
    key TEXT PRIMARY KEY,
    value TEXT
);
