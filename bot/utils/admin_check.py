"""
Admin check utility for the engagement bot.
"""

import logging
from telegram import Update
from telegram.ext import ContextTypes
import config

logger = logging.getLogger(__name__)


async def admin_only(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Check if the user is an admin.

    Args:
        update: Telegram update object
        context: Bot context

    Returns:
        True if user is admin, False otherwise
    """
    try:
        if not update.effective_user:
            logger.warning("admin_only called without effective_user")
            return False
        user_id = update.effective_user.id

        # Check if user is in admin list
        if user_id in config.ADMIN_IDS:
            return True

        # Check if user is chat admin (for group chats)
        if update.effective_chat.type in ["group", "supergroup"]:
            try:
                chat_member = await context.bot.get_chat_member(
                    chat_id=update.effective_chat.id, user_id=user_id
                )
                if chat_member.status in ["administrator", "creator"]:
                    return True
            except Exception as e:
                logger.warning(f"Could not check chat admin status: {e}")

        # Send access denied message
        message = update.effective_message
        if message:
            await message.reply_text(
                "🚫 **Access Denied**\n\n"
                "This command is only available to administrators.",
                parse_mode="Markdown",
            )
        return False

    except Exception:
        logger.exception("Error in admin_only check")
        message = update.effective_message
        if message:
            await message.reply_text("❌ Error checking admin permissions.")
        return False


async def is_admin(
    user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """
    Check if a user is an admin without sending messages.

    Args:
        user_id: User ID to check
        chat_id: Chat ID
        context: Bot context

    Returns:
        True if user is admin, False otherwise
    """
    try:
        # Check if user is in global admin list
        if user_id in config.ADMIN_IDS:
            return True

        # Check if user is chat admin
        try:
            chat_member = await context.bot.get_chat_member(
                chat_id=chat_id, user_id=user_id
            )
            return chat_member.status in ["administrator", "creator"]
        except Exception:
            return False

    except Exception:
        logger.exception("Error checking admin status")
        return False


async def admin_only_dm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Ensure the command is used in a private (DM) chat and by an admin.

    Returns True only if the chat is private and the user is an admin.
    If called from a group, sends a friendly message explaining the DM-only restriction.
    """
    try:
        # Enforce DM-only
        if update.effective_chat.type != "private":
            # Prefer replying to message when available
            message = update.effective_message
            if message:
                try:
                    await message.reply_text(
                        "This command is only available in bot DM. Please message the bot directly."
                    )
                except Exception:
                    logger.exception("Failed to send admin_only_dm reply")
            elif getattr(update, "callback_query", None):
                await update.callback_query.answer(
                    "This command is only available in bot DM.", show_alert=True
                )
            return False

        # Now perform normal admin check
        return await admin_only(update, context)

    except Exception:
        logger.exception("Error in admin_only_dm")
        message = update.effective_message
        if message:
            try:
                await message.reply_text("❌ Error checking admin permissions.")
            except Exception:
                logger.exception("Failed to send admin_only_dm error reply")
        return False
