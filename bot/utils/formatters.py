"""
Formatting utilities for messages and data display.
"""


from datetime import datetime, timezone
from typing import Optional
from telegram.helpers import escape_markdown


def format_username(username: str, with_at: bool = True) -> str:
    """
    Format a username consistently.
    
    Args:
        username: The username
        with_at: Whether to include @ prefix
        
    Returns:
        Formatted username
    """
    username = username.lstrip('@')
    return f"@{username}" if with_at else username


def format_timestamp(timestamp: str) -> str:
    """
    Format ISO timestamp to readable format.
    
    Args:
        timestamp: ISO format timestamp
        
    Returns:
        Formatted timestamp
    """
    try:
        dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except:
        return timestamp


def format_amount(amount: float, currency: str = "USD") -> str:
    """
    Format payment amount.
    
    Args:
        amount: Amount to format
        currency: Currency code
        
    Returns:
        Formatted amount string
    """
    return f"${amount:.2f} {currency}"


def escape_markdown_v2(text: str) -> str:
    """
    Escape text for MarkdownV2 parse mode.
    
    Args:
        text: Text to escape
        
    Returns:
        Escaped text
    """
    return escape_markdown(text, version=2)


def format_drop_message(username: str, x_handle: str, link: str, accepted: bool = False) -> str:
    """
    Format a drop message for display.
    
    Args:
        username: Telegram username
        x_handle: X/Twitter handle
        link: The link
        accepted: Whether drop is accepted
        
    Returns:
        Formatted message
    """
    status = "✅ Drop accepted" if accepted else "🔁 Pending drop"
    return f"{status}\n👤 TG: @{username}\n🐦 X: @{x_handle}\n🔗 {link}"


def format_payment_invoice(amount: float, description: str, gateway: str) -> str:
    """
    Format payment invoice message.
    
    Args:
        amount: Payment amount
        description: Payment description
        gateway: Payment gateway name
        
    Returns:
        Formatted invoice message
    """
    return (
        f"💳 **Payment Invoice**\n\n"
        f"Amount: {format_amount(amount)}\n"
        f"Description: {description}\n"
        f"Gateway: {gateway.title()}\n\n"
        f"Please complete payment to continue."
    )