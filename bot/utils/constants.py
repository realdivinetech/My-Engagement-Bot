"""
Constants and configuration values for the engagement bot.
"""

# Bot modes
MODE_SESSION = "session"
MODE_LINKS_20 = "links:20"
MODE_LINKS_30 = "links:30"

# Topic modes (legacy constants for backward compatibility)
SESSION_MODE = "session"
REACTION_20_MODE = "links:20"
REACTION_30_MODE = "links:30"
PAID_MODE = "paid"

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
DB_VERSION = "1.0"
DB_TIMEOUT = 30

# Logging
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
LOG_LEVEL = "INFO"