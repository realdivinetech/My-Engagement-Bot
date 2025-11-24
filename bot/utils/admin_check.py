"""
Admin utilities for checking permissions.
"""


from typing import Optional
from telegram import Update
from telegram.ext import ContextTypes
import config

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Check if user is an admin.
    Checks both config.py ADMIN_IDS and Telegram group admin status.
    """
    user_id = update.effective_user.id
    
    # Check config.py admin list first
    if config.is_admin(user_id):
        return True
    
    # Check Telegram group admin status
    try:
        chat_member = await context.bot.get_chat_member(
            update.effective_chat.id,
            user_id
        )
        return chat_member.status in ['administrator', 'creator']
    except Exception:
        return False

async def admin_only(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Decorator-like function to check admin access.
    Returns True if user is admin, False otherwise.
    Sends error message if not admin.
    """
    if await is_admin(update, context):
        return True
    
    await update.message.reply_text(
        "❌ Admin access required. Only authorized administrators can use this command."
    )
    return False

def get_admin_ids() -> list:
    """Get list of admin IDs from config."""
    return config.ADMIN_IDS