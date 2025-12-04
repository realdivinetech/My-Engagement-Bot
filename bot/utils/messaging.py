import logging
import asyncio
from typing import Optional
from telegram import Bot
from telegram.error import TelegramError, Forbidden
from html import escape as html_escape

logger = logging.getLogger(__name__)


async def safe_send_dm(
    bot: Bot,
    user_id: int,
    text: str,
    group_id: Optional[int] = None,
    mention_username: Optional[str] = None,
    parse_mode: Optional[str] = None,
) -> bool:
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


async def delete_message_later(
    bot: Bot, chat_id: int, message_id: int, delay_seconds: int
) -> None:
    try:
        await asyncio.sleep(delay_seconds)
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception as e:
        logger.info(f"Failed to delete message {message_id} in {chat_id}: {e}")


async def safe_send_group_message_with_delete(
    context_or_bot,
    user_id: int,
    text: str,
    group_id: int,
    trigger_message_id: Optional[int] = None,
    parse_mode: str = "HTML",
    disable_preview: bool = True,
    disable_notification: bool = False,
) -> bool:
    try:
        bot = context_or_bot.bot if hasattr(context_or_bot, "bot") else context_or_bot
        user = await bot.get_chat(user_id)
        display = user.first_name or str(user_id)
        mention = f"<a href=\"tg://user?id={user_id}\">{html_escape(display)}</a>"
        message_text = f"{mention} {html_escape(text)}"
        sent = await bot.send_message(
            chat_id=group_id,
            text=message_text,
            parse_mode=parse_mode,
            disable_web_page_preview=disable_preview,
            disable_notification=disable_notification,
        )
        if sent and getattr(sent, "message_id", None):
            asyncio.create_task(
                delete_message_later(bot, group_id, sent.message_id, 60)
            )
        if trigger_message_id:
            asyncio.create_task(
                delete_message_later(bot, group_id, trigger_message_id, 60)
            )
        return True
    except Exception as e:
        logger.error(
            f"Error sending group message to {user_id} in group {group_id}: {e}"
        )
        return False
