-- 001_initial.sql
-- Initial schema for My Engagement Bot

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS groups (
    chat_id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    approved BOOLEAN DEFAULT FALSE,
    active BOOLEAN DEFAULT TRUE,
    mode TEXT DEFAULT 'session',
    fine_amount REAL DEFAULT 5.00,
    drop_payment_amount REAL DEFAULT 6.00,
    max_drops_per_session INTEGER DEFAULT 1,
    session_timeout INTEGER DEFAULT 3600,
    signout_topic_id INTEGER
);

CREATE TABLE IF NOT EXISTS topics (
    topic_id INTEGER,
    group_id INTEGER,
    topic_name TEXT DEFAULT '',
    mode TEXT DEFAULT 'session',
    approved BOOLEAN DEFAULT FALSE,
    signout_topic_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (topic_id, group_id),
    FOREIGN KEY (group_id) REFERENCES groups(chat_id)
);

CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    tg_username TEXT,
    x_username TEXT,
    points INTEGER DEFAULT 0,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    chat_title TEXT,
    start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    end_time TIMESTAMP,
    active BOOLEAN DEFAULT TRUE,
    signout_active BOOLEAN DEFAULT FALSE,
    signout_start TIMESTAMP,
    signout_end TIMESTAMP,
    start_message_id INTEGER,
    topic_id INTEGER,
    FOREIGN KEY (chat_id) REFERENCES groups(chat_id)
);

CREATE TABLE IF NOT EXISTS drops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER,
    chat_id INTEGER NOT NULL,
    tg_id INTEGER NOT NULL,
    tg_username TEXT,
    x_username TEXT,
    link TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    message_id INTEGER,
    topic_id INTEGER,
    bot_message_id INTEGER,
    accepted BOOLEAN DEFAULT FALSE,
    accepted_at TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES sessions(id),
    FOREIGN KEY (tg_id) REFERENCES users(tg_id)
);

CREATE TABLE IF NOT EXISTS reactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    drop_id INTEGER NOT NULL,
    reacted_by_tg_id INTEGER NOT NULL,
    reacted_by_tg_username TEXT,
    emoji TEXT NOT NULL,
    reacted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (drop_id) REFERENCES drops(id),
    FOREIGN KEY (reacted_by_tg_id) REFERENCES users(tg_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    currency TEXT DEFAULT 'USD',
    gateway TEXT NOT NULL,
    invoice_id TEXT UNIQUE,
    status TEXT DEFAULT 'pending',
    purpose TEXT NOT NULL,
    chat_id INTEGER,
    session_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    metadata TEXT,
    FOREIGN KEY (user_id) REFERENCES users(tg_id)
);

CREATE TABLE IF NOT EXISTS bans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    tg_username TEXT,
    x_username TEXT,
    reason TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    chat_id INTEGER,
    ban_type TEXT DEFAULT 'temporary',
    fine_amount REAL,
    payment_id INTEGER,
    expires_at TIMESTAMP,
    FOREIGN KEY (tg_id) REFERENCES users(tg_id),
    FOREIGN KEY (payment_id) REFERENCES payments(id)
);

CREATE TABLE IF NOT EXISTS reputation (
    tg_id INTEGER PRIMARY KEY,
    score INTEGER DEFAULT 0,
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tg_id) REFERENCES users(tg_id)
);
