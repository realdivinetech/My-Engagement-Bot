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
        user_id = update.effective_user.id
        
        # Check if user is in admin list
        if user_id in config.ADMIN_IDS:
            return True
        
        # Check if user is chat admin (for group chats)
        if update.effective_chat.type in ['group', 'supergroup']:
            try:
                chat_member = await context.bot.get_chat_member(
                    chat_id=update.effective_chat.id,
                    user_id=user_id
                )
                if chat_member.status in ['administrator', 'creator']:
                    return True
            except Exception as e:
                logger.warning(f"Could not check chat admin status: {e}")
        
        # Send access denied message
        await update.message.reply_text(
            "🚫 **Access Denied**\n\n"
            "This command is only available to administrators.",
            parse_mode='Markdown'
        )
        return False
        
    except Exception as e:
        logger.error(f"Error in admin_only check: {e}")
        await update.message.reply_text("❌ Error checking admin permissions.")
        return False

async def is_admin(user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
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
                chat_id=chat_id,
                user_id=user_id
            )
            return chat_member.status in ['administrator', 'creator']
        except:
            return False
            
    except Exception as e:
        logger.error(f"Error checking admin status: {e}")
        return False