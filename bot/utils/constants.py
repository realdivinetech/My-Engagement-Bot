"""
Constants and configuration values for the bot.
"""


import re

# Regex patterns
X_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:x\.com|twitter\.com)/([^/]+)/status/(\d+)",
    re.IGNORECASE
)

# Session modes
MODE_SESSION = "session"
MODE_LINKS_20 = "links:20"
MODE_LINKS_30 = "links:30"
MODE_PAID = "paid"

# Payment gateways
GATEWAY_CRYPTOMUS = "cryptomus"
GATEWAY_HELKET = "helket"

# Reputation points
REP_SIGNOUT = 10
REP_NO_SIGNOUT = -10
REP_FAKE_DONE = -20
REP_MULTIPLE_LINKS = -5
REP_CONFLICT = -5
REP_WARNING = -30
REP_GLOBAL_BAN = -50

# Time constants
REMINDER_INTERVAL_MINUTES = 10
WEEKLY_RESET_DAY = 0  # Monday

# Payment status
PAYMENT_PENDING = "pending"
PAYMENT_PROCESSING = "processing"
PAYMENT_COMPLETED = "completed"
PAYMENT_FAILED = "failed"
PAYMENT_EXPIRED = "expired"

# Ban types
BAN_TEMPORARY = "temporary"
BAN_PERMANENT = "permanent"
BAN_PAYMENT_REQUIRED = "payment_required"

# Message templates
MSG_SESSION_STARTED = "📢 Session started! Drop your X links now."
MSG_SESSION_ENDED = "📢 Session ended. Signout period started! Say 'done' to sign out and earn +10 rep."
MSG_SIGNOUT_SUCCESS = "✅ The user with the xid {xid} has signed out!"
MSG_DROP_ACCEPTED = "✅ Drop accepted"
MSG_DROP_PENDING = "🔁 Pending drop"

# Limits
MAX_DROPS_PER_SESSION = 1
MAX_PENDING_PAYMENTS = 5
PAYMENT_REMINDER_HOURS = 24