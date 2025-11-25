import logging
from typing import Optional
from telegram import Bot
from telegram.error import TelegramError, Forbidden

logger = logging.getLogger(__name__)

async def safe_send_dm(bot: Bot, user_id: int, text: str,
                       group_id: Optional[int] = None,
                       mention_username: Optional[str] = None,
                       parse_mode: Optional[str] = None) -> bool:
    """
    Safely attempt to DM a user. If DM fails (user blocked the bot or never started),
    optionally fall back to posting a notice in the group mentioning the user.

    Args:
        bot: Telegram Bot instance
        user_id: Target Telegram user id
        text: DM text to send
        group_id: Optional group id for fallback notification
        mention_username: Optional '@username' to mention in the group fallback
        parse_mode: Optional parse mode for DM text

    Returns:
        True if DM sent successfully; False if fallback used or both failed.
    """
    try:
        await bot.send_message(chat_id=user_id, text=text, parse_mode=parse_mode)
        return True
    except (Forbidden, TelegramError) as e:
        logger.info(f"DM to {user_id} failed: {e}")
        # Fallback: post in group if available
        if group_id:
            fallback = (
                f"⚠️ Could not DM {mention_username or user_id}. "
                f"Ask them to start the bot so they can receive messages."
            )
            try:
                await bot.send_message(chat_id=group_id, text=fallback)
            except Exception as ge:
                logger.warning(f"Group fallback failed in {group_id}: {ge}")
        return False
    except Exception as e:
        logger.error(f"Unexpected DM error to {user_id}: {e}")
        return False

