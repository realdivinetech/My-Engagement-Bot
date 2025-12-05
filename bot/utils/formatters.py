"""
Formatting utilities for the engagement bot.
"""

import logging
import re
from typing import Dict, Any, List, Union, Optional
from ..database.models import Session as SessionModel
from ..database.db_manager import DatabaseManager

logger = logging.getLogger(__name__)


async def format_admin_stats(db_manager: DatabaseManager, chat_id: int) -> str:
    """
    Format admin statistics for display.

    Args:
        db_manager: Database manager instance
        chat_id: Chat ID

    Returns:
        Formatted statistics string
    """
    try:
        # Get basic stats
        total_users = await db_manager.get_user_count(chat_id)
        active_sessions = await db_manager.get_active_sessions_count(chat_id)
        total_drops = await db_manager.get_total_drops_count(chat_id)
        pending_payments = await db_manager.get_pending_payments_count()

        stats = f"""
**📊 Group Statistics:**
• Total Users: {total_users}
• Active Sessions: {active_sessions}
• Total Drops: {total_drops}
• Pending Payments: {pending_payments}
        """

        return stats.strip()

    except Exception as e:
        logger.error(f"Error formatting admin stats: {e}")
        return "📊 **Statistics unavailable**"


async def format_topic_list(topics: List[Dict[str, Any]], signout_topic_id: Optional[int] = None) -> str:
    """
    Format topics list for display.

    Args:
        topics: List of topic dictionaries

    Returns:
        Formatted topics string
    """
    try:
        if not topics:
            return "No topics found."

        topics_text = "📋 **Topics:**\n\n"

        for topic in topics:
            topic_id = topic.get("topic_id")
            topic_name = topic.get("topic_name", f"Topic {topic_id}")
            mode = topic.get("mode", "session")
            approved = topic.get("approved", False)

            status_emoji = "✅" if approved else "⏳"
            mode_text = mode
            if signout_topic_id and topic_id == signout_topic_id:
                mode_text = "signout"

            if isinstance(mode_text, str) and mode_text.startswith("links:"):
                try:
                    cnt = int(str(mode_text).split(":")[1])
                    mode_text = f"links:{cnt}"
                except Exception:
                    mode_text = "links"

            topics_text += f"{status_emoji} **{topic_name}** (ID: {topic_id})\n"
            topics_text += f"   Mode: {mode_text}\n"
            topics_text += f"   Status: {'Approved' if approved else 'Pending'}\n\n"

        return topics_text

    except Exception as e:
        logger.error(f"Error formatting topic list: {e}")
        return "Error formatting topics."


def format_user_stats(user_data: Dict[str, Any]) -> str:
    """
    Format user statistics for display.

    Args:
        user_data: User data dictionary

    Returns:
        Formatted user stats string
    """
    try:
        username = user_data.get("username", "Unknown")
        points = user_data.get("points", 0)
        drops = user_data.get("drops", 0)

        is_handle = bool(re.fullmatch(r"[A-Za-z0-9_]{5,32}", str(username)))
        username_display = f"@{username}" if is_handle else str(username)

        stats = f"""
👤 **User Statistics**

**Username:** {username_display}
**Points:** {points}
**Total Drops:** {drops}
        """

        return stats.strip()

    except Exception as e:
        logger.error(f"Error formatting user stats: {e}")
        return "Error formatting user statistics."


def format_session_info(session_data: Union[Dict[str, Any], SessionModel]) -> str:
    """
    Format session information for display.

    Args:
        session_data: Session data dictionary

    Returns:
        Formatted session info string
    """
    try:
        # Support SessionModel or dict
        if hasattr(session_data, "id"):
            session_id = getattr(session_data, "id")
            chat_title = getattr(session_data, "chat_title", "Unknown")
            start_time = getattr(session_data, "start_time", None)
            active = getattr(session_data, "active", False)
        else:
            session_id = session_data.get("id")
            chat_title = session_data.get("chat_title", "Unknown")
            start_time = session_data.get("start_time")
            active = session_data.get("active", False)

        status = "🟢 Active" if active else "🔴 Inactive"

        info = f"""
📋 **Session Information**

**ID:** {session_id}
**Chat:** {chat_title}
**Started:** {start_time}
**Status:** {status}
        """

        return info.strip()

    except Exception as e:
        logger.error(f"Error formatting session info: {e}")
        return "Error formatting session information."


def format_payment_info(payment_data: Dict[str, Any]) -> str:
    """
    Format payment information for display.

    Args:
        payment_data: Payment data dictionary

    Returns:
        Formatted payment info string
    """
    try:
        amount = payment_data.get("amount", 0)
        currency = payment_data.get("currency", "USD")
        status = payment_data.get("status", "unknown")
        gateway = payment_data.get("gateway", "unknown")
        created_at = payment_data.get("created_at")

        info = f"""
💰 **Payment Information**

**Amount:** {amount:.2f} {currency}
**Status:** {status.title()}
**Gateway:** {gateway.title()}
**Created:** {created_at}
        """

        return info.strip()

    except Exception as e:
        logger.error(f"Error formatting payment info: {e}")
        return "Error formatting payment information."


def format_leaderboard(users: List[Dict[str, Any]], limit: int = 10) -> str:
    """
    Format leaderboard for display.

    Args:
        users: List of user dictionaries sorted by points
        limit: Maximum number of users to show

    Returns:
        Formatted leaderboard string
    """
    try:
        if not users:
            return "🏆 **Leaderboard**\n\nNo users found."

        leaderboard = "🏆 **Leaderboard**\n\n"

        for i, user in enumerate(users[:limit], 1):
            username = user.get("username", "Unknown")
            points = user.get("points", 0)

            # Add medal emojis for top 3
            if i == 1:
                medal = "🥇"
            elif i == 2:
                medal = "🥈"
            elif i == 3:
                medal = "🥉"
            else:
                medal = f"{i}."

            leaderboard += f"{medal} @{username} - {points} points\n"

        return leaderboard

    except Exception as e:
        logger.error(f"Error formatting leaderboard: {e}")
        return "Error formatting leaderboard."


def format_time_duration(seconds: int) -> str:
    """
    Format duration in seconds to human readable format.

    Args:
        seconds: Duration in seconds

    Returns:
        Formatted duration string
    """
    try:
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            minutes = seconds // 60
            return f"{minutes}m"
        else:
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            if minutes > 0:
                return f"{hours}h {minutes}m"
            else:
                return f"{hours}h"

    except Exception as e:
        logger.error(f"Error formatting time duration: {e}")
        return "Unknown"


def truncate_text(text: str, max_length: int = 100) -> str:
    """
    Truncate text to specified length with ellipsis.

    Args:
        text: Text to truncate
        max_length: Maximum length

    Returns:
        Truncated text
    """
    if max_length < 4:
        return text[:max_length]
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."


def format_drop_message(drop_data: Dict[str, Any]) -> str:
    """
    Format a drop message for display.

    Args:
        drop_data: Drop data dictionary containing user info, link, etc.

    Returns:
        Formatted drop message string
    """
    try:
        user_id = drop_data.get("user_id")
        username = drop_data.get("username", "Unknown")
        twitter_handle = drop_data.get("twitter_handle")
        link = drop_data.get("link", "")
        topic_id = drop_data.get("topic_id")

        # Format username
        user_display = f"@{username}" if username != "Unknown" else f"User {user_id}"

        # Format Twitter handle
        if twitter_handle:
            twitter_display = f"@{twitter_handle}"
        else:
            twitter_display = "Unknown"

        # Format topic info
        topic_info = f" (Topic {topic_id})" if topic_id else ""

        message = f"""
🚀 **New Drop{topic_info}**

👤 **User:** {user_display}
🐦 **Twitter:** {twitter_display}
🔗 **Link:** {link}

✨ **Reactions:** 0
🔥 Engage with the post and then tap "✔ I engaged"
        """.strip()

        return message

    except Exception as e:
        logger.error(f"Error formatting drop message: {e}")
        return "Error formatting drop message."


def format_notification_message(notification_data: Dict[str, Any]) -> str:
    """
    Format a notification message for display.

    Args:
        notification_data: Notification data dictionary containing type, message, etc.

    Returns:
        Formatted notification message string
    """
    try:
        notification_type = notification_data.get("type", "info")
        message = notification_data.get("message", "")
        user_id = notification_data.get("user_id")
        username = notification_data.get("username", "Unknown")

        # Format notification type emoji
        type_emojis = {
            "info": "ℹ️",
            "warning": "⚠️",
            "error": "❌",
            "success": "✅",
            "ban": "🚫",
            "unban": "✅",
            "payment": "💰",
            "session": "📋",
        }

        emoji = type_emojis.get(notification_type.lower(), "📢")

        # Format username
        user_display = f"@{username}" if username != "Unknown" else f"User {user_id}"

        # Create the formatted message
        formatted_message = f"""
{emoji} **Notification**

👤 **User:** {user_display}
📝 **Message:** {message}
        """.strip()

        return formatted_message

    except Exception as e:
        logger.error(f"Error formatting notification message: {e}")
        return "Error formatting notification message."


def format_ban_message(ban_data: Dict[str, Any]) -> str:
    """
    Format a ban message for display.

    Args:
        ban_data: Ban data dictionary containing user info, ban type, reason, etc.

    Returns:
        Formatted ban message string
    """
    try:
        user_id = ban_data.get("user_id")
        username = ban_data.get("username", "Unknown")
        ban_type = ban_data.get("ban_type", "temporary")
        reason = ban_data.get("reason", "No reason provided")
        duration = ban_data.get("duration")

        # Format username
        user_display = f"@{username}" if username != "Unknown" else f"User {user_id}"

        # Format ban type
        ban_type_display = ban_type.title()

        # Format duration if temporary
        duration_text = ""
        if ban_type.lower() == "temporary" and duration:
            duration_text = f" for {duration}"

        # Create the formatted message
        message = f"""
🚫 **User Banned**

👤 **User:** {user_display}
📋 **Type:** {ban_type_display}{duration_text}
📝 **Reason:** {reason}
        """.strip()

        return message

    except Exception as e:
        logger.error(f"Error formatting ban message: {e}")
        return "Error formatting ban message."


def format_payment_options(payment_data: Dict[str, Any]) -> str:
    """
    Format payment options for display.

    Args:
        payment_data: Payment data dictionary containing amount, currency, etc.

    Returns:
        Formatted payment options string
    """
    try:
        amount = payment_data.get("amount", 0)
        currency = payment_data.get("currency", "USD")
        description = payment_data.get("description", "Payment")

        # Create the formatted message
        message = f"""
💰 **Payment Required**

📝 **Description:** {description}
💵 **Amount:** {amount:.2f} {currency}

Choose your payment method below:
        """.strip()

        return message

    except Exception as e:
        logger.error(f"Error formatting payment options: {e}")
        return "Error formatting payment options."


def format_amount(amount: float, currency: str = "USD") -> str:
    """
    Format amount with currency for display.

    Args:
        amount: Amount to format
        currency: Currency code

    Returns:
        Formatted amount string
    """
    try:
        return f"{amount:.2f} {currency.upper()}"
    except Exception as e:
        logger.error(f"Error formatting amount: {e}")
        return f"{amount} {currency}"


def format_payment_invoice(invoice_data: Dict[str, Any]) -> str:
    """
    Format payment invoice for display.

    Args:
        invoice_data: Invoice data dictionary containing payment details

    Returns:
        Formatted invoice string
    """
    try:
        invoice_id = invoice_data.get("invoice_id", "Unknown")
        amount = invoice_data.get("amount", 0)
        currency = invoice_data.get("currency", "USD")
        description = invoice_data.get("description", "Payment")
        status = invoice_data.get("status", "pending")
        created_at = invoice_data.get("created_at", "Unknown")

        # Format status with emoji
        status_emojis = {
            "pending": "⏳",
            "paid": "✅",
            "expired": "❌",
            "cancelled": "🚫",
        }
        status_emoji = status_emojis.get(status.lower(), "❓")

        # Create the formatted invoice
        invoice = f"""
💳 **Payment Invoice**

🆔 **Invoice ID:** {invoice_id}
📝 **Description:** {description}
💵 **Amount:** {format_amount(amount, currency)}
{status_emoji} **Status:** {status.title()}
📅 **Created:** {created_at}
        """.strip()

        return invoice

    except Exception as e:
        logger.error(f"Error formatting payment invoice: {e}")
        return "Error formatting payment invoice."
