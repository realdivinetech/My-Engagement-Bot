"""
Validation utilities for the engagement bot.
"""

import re
import logging
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


def validate_topic_id(topic_id: str) -> bool:
    """
    Validate topic ID format.

    Args:
        topic_id: Topic ID string

    Returns:
        True if valid, False otherwise
    """
    try:
        # Topic ID should be a positive integer
        topic_int = int(topic_id)
        return topic_int > 0
    except (ValueError, TypeError):
        return False


def validate_amount(amount: float) -> bool:
    """
    Validate payment amount.

    Args:
        amount: Amount to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        # Amount should be positive and reasonable
        return 0.01 <= amount <= 1000.0
    except (ValueError, TypeError):
        return False


def validate_url(url: str) -> bool:
    """
    Validate URL format.

    Args:
        url: URL to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except Exception:
        return False


def validate_telegram_username(username: str) -> bool:
    """Validate Telegram username format (5–32 chars, letters/digits/underscore)."""
    try:
        if not username:
            return False
        u = username.strip()
        if u.startswith("@"):
            u = u[1:]
        if len(u) < 5 or len(u) > 32:
            return False
        return re.fullmatch(r"[A-Za-z0-9_]+", u) is not None
    except Exception:
        return False


def validate_twitter_url(url: str) -> bool:
    """
    Validate Twitter/X URL format.

    Args:
        url: URL to validate

    Returns:
        True if valid Twitter/X URL, False otherwise
    """
    try:
        if not validate_url(url):
            return False

        # Check if it's a Twitter/X domain
        parsed = urlparse(url)
        valid_domains = ["twitter.com", "x.com", "www.twitter.com", "www.x.com"]

        return parsed.netloc.lower() in valid_domains
    except Exception:
        return False


def validate_username(username: str) -> bool:
    """
    Validate username format.

    Args:
        username: Username to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        # Remove @ if present
        username = username.lstrip("@")

        # Username should be 1-15 characters, alphanumeric + underscore
        pattern = r"^[a-zA-Z0-9_]{1,15}$"
        return bool(re.match(pattern, username))
    except Exception:
        return False


def validate_twitter_handle(handle: str) -> bool:
    """
    Validate Twitter handle format.

    Args:
        handle: Twitter handle to validate

    Returns:
        True if valid, False otherwise
    """
    return validate_username(handle)


def validate_telegram_user_id(user_id: str) -> bool:
    """
    Validate Telegram user ID.

    Args:
        user_id: User ID to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        # Telegram user IDs are positive integers
        user_int = int(user_id)
        return user_int > 0
    except (ValueError, TypeError):
        return False


def validate_chat_id(chat_id: str) -> bool:
    """
    Validate chat ID format.

    Args:
        chat_id: Chat ID to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        # Chat IDs can be positive (private) or negative (groups)
        chat_int = int(chat_id)
        return chat_int != 0
    except (ValueError, TypeError):
        return False


def validate_reaction_count(count: str) -> bool:
    """
    Validate reaction count.

    Args:
        count: Reaction count to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        count_int = int(count)
        return 1 <= count_int <= 100
    except (ValueError, TypeError):
        return False


def validate_session_timeout(timeout: str) -> bool:
    """
    Validate session timeout in minutes.

    Args:
        timeout: Timeout to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        timeout_int = int(timeout)
        return 0 <= timeout_int <= 1440  # Max 24 hours
    except (ValueError, TypeError):
        return False


def sanitize_input(text: str, max_length: int = 1000) -> str:
    """
    Sanitize user input.

    Args:
        text: Text to sanitize
        max_length: Maximum allowed length

    Returns:
        Sanitized text
    """
    try:
        if not isinstance(text, str):
            return ""

        # Remove control characters and limit length
        sanitized = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text)
        return sanitized[:max_length].strip()
    except Exception:
        return ""


def extract_command_args(text: str, command: str) -> Optional[str]:
    """
    Extract arguments from a command message.

    Args:
        text: Full message text
        command: Command name (without /)

    Returns:
        Arguments string or None
    """
    try:
        # Remove the command part and return the rest
        # Escape the command to avoid regex injection and preserve case-sensitivity
        pattern = rf"^/{re.escape(command)}\s*(.*)$"
        match = re.match(pattern, text.strip())

        if match:
            args = match.group(1).strip()
            return args if args else None

        return None
    except Exception:
        return None


def is_valid_currency(currency: str) -> bool:
    """
    Validate currency code.

    Args:
        currency: Currency code to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        # Common cryptocurrency and fiat currencies
        valid_currencies = {
            "USD",
            "EUR",
            "GBP",
            "BTC",
            "ETH",
            "USDT",
            "USDC",
            "LTC",
            "BCH",
            "XRP",
            "ADA",
            "DOT",
            "LINK",
            "BNB",
        }

        return currency.upper() in valid_currencies
    except Exception:
        return False


def validate_payment_purpose(purpose: str) -> bool:
    """
    Validate payment purpose.

    Args:
        purpose: Payment purpose to validate

    Returns:
        True if valid, False otherwise
    """
    try:
        valid_purposes = {
            "fine",
            "drop_permission",
            "subscription",
            "premium",
            "donation",
        }

        return purpose.lower() in valid_purposes
    except Exception:
        return False


def validate_usdt_address(network: str, address: str) -> bool:
    try:
        if not network or not address:
            return False
        n = network.strip().lower()
        a = address.strip()
        if n in {"bsc", "eth", "polygon", "arbitrum"}:
            return bool(re.fullmatch(r"0x[a-fA-F0-9]{40}", a))
        if n in {"tron", "trc20"}:
            return bool(re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33,34}", a))
        if n in {"sol", "solana"}:
            return bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", a))
        if n in {"ton"}:
            if re.fullmatch(r"(EQ|UQ)[A-Za-z0-9_-]{46}", a):
                return True
            if re.fullmatch(r"0:[a-fA-F0-9]{64}", a):
                return True
            return False
        return False
    except Exception:
        return False


def validate_twitter_link(link: str) -> bool:
    """
    Validate if a link is a valid Twitter/X link.

    Args:
        link: Link to validate

    Returns:
        True if valid Twitter/X link, False otherwise
    """
    try:
        from ..utils.constants import TWITTER_URL_PATTERNS

        return any(re.search(pattern, link.strip(), re.IGNORECASE) for pattern in TWITTER_URL_PATTERNS)
    except Exception:
        return False


def extract_twitter_handle(link: str) -> Optional[str]:
    """
    Extract Twitter handle from a Twitter/X link.

    Args:
        link: Twitter/X link

    Returns:
        Twitter handle or None if not found
    """
    try:
        # Parse the URL
        parsed = urlparse(link.strip())
        if not parsed.netloc or not parsed.path:
            return None

        # Extract handle from path
        path_parts = parsed.path.strip("/").split("/")
        if len(path_parts) >= 1:
            handle = path_parts[0]
            # Validate the handle format
            if validate_username(handle):
                return handle

        return None
    except Exception:
        return None


def extract_tweet_id(link: str) -> Optional[str]:
    """
    Extract tweet/status ID from a Twitter/X link.
    """
    try:
        parsed = urlparse(link.strip())
        path_parts = parsed.path.strip("/").split("/")
        for i, part in enumerate(path_parts):
            if part.lower() == "status" and i + 1 < len(path_parts):
                status_id = path_parts[i + 1]
                import re

                if re.match(r"^\d+$", status_id):
                    return status_id
        return None
    except Exception:
        return None


def validate_ban_duration(duration: str) -> bool:
    """
    Validate ban duration format.

    Args:
        duration: Duration string (e.g., "1h", "30m", "7d")

    Returns:
        True if valid, False otherwise
    """
    try:
        if not duration:
            return False

        # Remove whitespace
        duration = duration.strip().lower()

        # Check format: number + unit
        import re

        pattern = r"^(\d+)([hmd])$"
        match = re.match(pattern, duration)

        if not match:
            return False

        number = int(match.group(1))
        unit = match.group(2)

        # Validate ranges
        if unit == "h" and not (1 <= number <= 168):  # 1 hour to 1 week
            return False
        elif unit == "m" and not (1 <= number <= 10080):  # 1 minute to 1 week
            return False
        elif unit == "d" and not (
            1 <= number <= 366
        ):  # 1 day to 366 days (Telegram max)
            return False

        return True
    except Exception:
        return False
