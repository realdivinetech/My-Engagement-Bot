"""
Constants and configuration values for the engagement bot.
"""

# Bot modes (canonical names)
MODE_SESSION = "session"
MODE_LINKS_20 = "links:20"
MODE_LINKS_30 = "links:30"
PAID_MODE = "paid"

# Backwards-compatible aliases (keep these for imports elsewhere; prefer canonical names)
SESSION_MODE = MODE_SESSION
REACTION_20_MODE = MODE_LINKS_20
REACTION_30_MODE = MODE_LINKS_30

# Available topic modes
TOPIC_MODES = {
    "session": "Session Mode - Users drop links during active sessions",
    "links": "Links Mode - Users must get specified reactions to drop links"
}

# Admin commands help text
ADMIN_COMMANDS = {
    "/admin": "Show admin control panel",
    "/topics": "Manage topics and their modes",
    "/settopicmode": "Set topic mode (session or links:N)",
    "/setlinkscount": "Set required reaction count for links mode",
    "/setfine": "Set fine amount for bans",
    "/setdroppayment": "Set payment amount for paid drops",
    "/setmaxdrops": "Set maximum drops per session",
    "/setsessiontimeout": "Set session timeout in minutes",
    "/pendingpayments": "View pending payments",
    "/paymentsettings": "Configure payment settings",
    "/setupgateway": "Setup payment gateway",
    "/viewgateways": "View configured payment gateways",
    "/togglegateway": "Enable/disable payment gateway",
    "/deletegateway": "Delete payment gateway configuration"
}

# Default values
DEFAULT_LINKS_COUNT = 20
MIN_LINKS_COUNT = 5
MAX_LINKS_COUNT = 100

# Payment statuses
PAYMENT_PENDING = "pending"
PAYMENT_COMPLETED = "completed"
PAYMENT_FAILED = "failed"
PAYMENT_EXPIRED = "expired"

# Gateway constants
GATEWAY_CRYPTOMUS = "cryptomus"
GATEWAY_HELEKET = "heleket"
# Backwards-compatible alias for the old misspelling
GATEWAY_HELKET = GATEWAY_HELEKET

# Reputation constants and scoring
# Small set of canonical reputation keys (other modules should reference these keys)
REP_SIGNOUT = "signout"
REP_FAKE_DONE = "fake_done"
REP_MULTIPLE_LINKS = "multiple_links"
REP_CONFLICT = "conflict"
REP_WARNING = "warning"
REP_GLOBAL_BAN = "global_ban"
REP_NO_SIGNOUT = "no_signout"

# Reputation values for different actions (aligned to reference implementation)
REPUTATION_VALUES = {
    # Positive actions
    "drop_accepted": 10,
    "engagement_quality": 5,
    REP_SIGNOUT: 10,
    # Negative actions
    REP_FAKE_DONE: -20,
    "fake_engagement": -20,
    REP_MULTIPLE_LINKS: -5,
    REP_CONFLICT: -5,
    REP_WARNING: -30,
    REP_GLOBAL_BAN: -50,
    REP_NO_SIGNOUT: -10
}

# Ban reasons
BAN_REASONS = {
    "spam": "Spamming messages",
    "fake_engagement": "Fake or scam engagement",
    "multiple_accounts": "Using multiple accounts",
    "harassment": "Harassing other users",
    "inappropriate_content": "Sharing inappropriate content",
    "violation": "General rule violation"
}

# Payment gateways
PAYMENT_GATEWAYS = {
    "cryptomus": "Cryptomus",
    "heleket": "Heleket"
}

# Ban types
BAN_TYPE_TEMPORARY = "temporary"
BAN_TYPE_PERMANENT = "permanent"
BAN_TYPE_FINE = "fine"

# Reaction emojis
VALID_REACTIONS = ["❤️", "👍", "🔥", "💯", "⭐", "🎯"]

# Rate limiting
MAX_MESSAGES_PER_MINUTE = 20
MAX_DROPS_PER_HOUR = 5
MAX_REACTIONS_PER_MINUTE = 10

# Database settings
# DB_VERSION kept out (not required); keep timeout configurable here
DB_TIMEOUT = 30

# Twitter URL patterns for link detection
TWITTER_URL_PATTERNS = [
    r'https?://(?:www\.)?twitter\.com/[a-zA-Z0-9_]+/status/\d+',
    r'https?://(?:www\.)?x\.com/[a-zA-Z0-9_]+/status/\d+',
    r'https?://(?:www\.)?twitter\.com/[a-zA-Z0-9_]+',
    r'https?://(?:www\.)?x\.com/[a-zA-Z0-9_]+'
]

# Signout patterns for session signout detection
# Use lowercase canonical patterns; handlers typically normalize input with `text.lower()`
SIGNOUT_PATTERNS = [
    "done",
    "signout",
    "sign out",
    "finished",
    "complete",
    "exit"
]

# Logging defaults (overridden by config.py if present)
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
