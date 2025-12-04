"""
Configuration file for the engagement bot.
Contains all bot settings and admin configurations.
"""


from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()


# Bot Configuration
BOT_TOKEN = os.getenv('BOT_TOKEN', '')


# Admin Configuration
def _parse_admin_ids() -> list:
    result = []
    for admin_id in os.getenv('ADMIN_IDS', '').split(','):
        admin_id = admin_id.strip()
        if admin_id:
            try:
                result.append(int(admin_id))
            except ValueError:
                pass
    return result


ADMIN_IDS = _parse_admin_ids()


# Database Configuration
DATABASE_PATH = os.getenv('DATABASE_PATH', './data/bot.db')


# ============================================================
# PAYMENT GATEWAY CONFIGURATION - NOW MANAGED IN DATABASE
# ============================================================
# Payment gateways are now configured by admins through bot commands.
# These environment variables are kept for backward compatibility
# but are NO LONGER USED by the bot.
#
# Admins should use these commands to configure payment gateways:
# - /setupgateway - Interactive setup for Cryptomus or Heleket
# - /viewgateways - View all configured gateways
# - /togglegateway <name> - Enable/disable a gateway
# - /deletegateway <name> - Remove gateway configuration
#
# All payment gateway credentials are now stored securely in the database
# and can be managed independently by each admin.
# ============================================================


# Webhook Configuration (optional for production)
WEBHOOK_URL = os.getenv('WEBHOOK_URL', '')
try:
    WEBHOOK_PORT = int(os.getenv('WEBHOOK_PORT', '8443'))
except ValueError:
    WEBHOOK_PORT = 8443


# Security Configuration
SECRET_KEY = os.getenv('SECRET_KEY', '')


# Feature Flags
ENABLE_PAYMENTS = os.getenv('ENABLE_PAYMENTS', 'true').lower() == 'true'
ENABLE_TOPICS = os.getenv('ENABLE_TOPICS', 'true').lower() == 'true'
ENABLE_ANALYTICS = os.getenv('ENABLE_ANALYTICS', 'true').lower() == 'true'


# Rate Limiting (Admin configurable)
MAX_DROPS_PER_SESSION = int(os.getenv('MAX_DROPS_PER_SESSION', '1'))
MAX_REACTIONS_PER_MINUTE = int(os.getenv('MAX_REACTIONS_PER_MINUTE', '10'))
MAX_PAYMENTS_PER_USER_PER_DAY = int(os.getenv('MAX_PAYMENTS_PER_USER_PER_DAY', '5'))


# Default Settings (Admin can override these)
DEFAULT_FINE_AMOUNT = float(os.getenv('DEFAULT_FINE_AMOUNT', '5.00'))
DEFAULT_DROP_PAYMENT = float(os.getenv('DEFAULT_DROP_PAYMENT', '6.00'))
try:
    DEFAULT_MUTE_FINE = float(os.getenv('MUTE_FINE_USD', '1.00'))
except ValueError:
    DEFAULT_MUTE_FINE = 1.00


# Logging Configuration
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FILE = os.getenv('LOG_FILE', './logs/bot.log')


# Bot Messages and Templates
MESSAGES = {
    'welcome': "Welcome to the engagement group! Use /manual to get started.",
    'session_started': "🚀 Session started! Drop your X/Twitter links now!",
    'session_ended': "🔚 Session ended. Thank you for participating!",
    'drop_rejected': "❌ Your drop was rejected. Reason: {reason}",
    'ban_notification': "🚫 You have been banned. Reason: {reason}. You can appeal by paying ${amount}.",
    'unban_notification': "✅ Your ban has been lifted! Welcome back!",
    'payment_success': "✅ Payment successful! ${amount} processed.",
    'payment_failed': "❌ Payment failed. Please try again.",
}


# Admin check function
def is_admin(user_id: int) -> bool:
    """Check if user is an admin."""
    return user_id in ADMIN_IDS


# Validation function to ensure required config is set
def validate_config():
    """Validate that all required configuration is present."""
    errors = []
    if not BOT_TOKEN:
        errors.append("BOT_TOKEN is not set in environment variables")
    if not ADMIN_IDS:
        errors.append("ADMIN_IDS is not set or empty in environment variables")

    # SECRET_KEY is optional; recommended for production but not required for startup
    # Keep a gentle check for default value if provided
    if SECRET_KEY == 'your_secret_key_change_this':
        errors.append("SECRET_KEY must be changed from default value")

    if errors:
        error_msg = "\n".join(errors)
        raise ValueError(f"Configuration validation failed:\n{error_msg}")
    return True


# Group settings that admins can modify
GROUP_SETTINGS = {
    'fine_amount': DEFAULT_FINE_AMOUNT,
    'drop_payment_amount': DEFAULT_DROP_PAYMENT,
    'max_drops_per_session': MAX_DROPS_PER_SESSION,
    'session_timeout': 3600,  # 1 hour default
    'require_signout': True,
    'auto_ban_violations': 3,
    'reputation_threshold': -50,
}

# Payment gateway: Heleket-only configuration
HELEKET_API_KEY = os.getenv('HELEKET_API_KEY', '')
HELEKET_SHOP_ID = os.getenv('HELEKET_SHOP_ID', '')

# Platform fee percent (e.g., 0.05 for 5%)
try:
    PLATFORM_FEE_PERCENT = float(os.getenv('PLATFORM_FEE_PERCENT', '0.05'))
except ValueError:
    PLATFORM_FEE_PERCENT = 0.05

# Monthly subscription amount in USD
try:
    SUBSCRIPTION_FEE_USD = float(os.getenv('SUBSCRIPTION_FEE_USD', '10.0'))
except ValueError:
    SUBSCRIPTION_FEE_USD = 10.0

# Bot creator/approver for payouts
try:
    CREATOR_ID = int(os.getenv('CREATOR_ID', '0'))
except ValueError:
    CREATOR_ID = 0
CREATOR_USERNAME = os.getenv('CREATOR_USERNAME', '@thedefiexpert1')
