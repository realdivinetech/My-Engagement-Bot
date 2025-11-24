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
        valid_domains = ['twitter.com', 'x.com', 'www.twitter.com', 'www.x.com']
        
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
        username = username.lstrip('@')
        
        # Username should be 1-15 characters, alphanumeric + underscore
        pattern = r'^[a-zA-Z0-9_]{1,15}$'
        return bool(re.match(pattern, username))
    except Exception:
        return False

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
        sanitized = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', text)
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
        pattern = rf'^/{command}\s*(.*)$'
        match = re.match(pattern, text.strip(), re.IGNORECASE)
        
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
            'USD', 'EUR', 'GBP', 'BTC', 'ETH', 'USDT', 'USDC',
            'LTC', 'BCH', 'XRP', 'ADA', 'DOT', 'LINK', 'BNB'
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
            'fine', 'drop_permission', 'subscription', 'premium', 'donation'
        }
        
        return purpose.lower() in valid_purposes
    except Exception:
        return False