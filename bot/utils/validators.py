"""
Validation utilities for links, users, and data.
"""


from typing import Optional, Tuple
from .constants import X_LINK_RE


def extract_x_from_link(link: str) -> Optional[Tuple[str, str]]:
    """
    Extract X username and status ID from a link.
    
    Args:
        link: The X/Twitter link
        
    Returns:
        Tuple of (username, status_id) or None if invalid
    """
    link_clean = link.split('?')[0].rstrip('/')
    match = X_LINK_RE.search(link_clean)
    if not match:
        return None
    return match.group(1), match.group(2)


def validate_username(username: str) -> bool:
    """
    Validate a Telegram or X username.
    
    Args:
        username: Username to validate
        
    Returns:
        True if valid, False otherwise
    """
    if not username:
        return False
    username = username.lstrip('@')
    return bool(username) and len(username) <= 32


def validate_payment_amount(amount: float) -> bool:
    """
    Validate payment amount.
    
    Args:
        amount: Amount to validate
        
    Returns:
        True if valid, False otherwise
    """
    return amount > 0 and amount <= 10000


def is_tracking_link(link: str) -> bool:
    """
    Check if a link contains tracking parameters.
    
    Args:
        link: Link to check
        
    Returns:
        True if tracking parameters detected
    """
    return '?' in link and any(param in link.lower() for param in ['utm_', 'ref=', 'source='])