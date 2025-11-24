"""
Admin handlers for the engagement bot.
Provides comprehensive admin menu and management commands.
"""

import logging
from typing import Dict, Any, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from ..database.db_manager import DatabaseManager
from ..services.topic_service import TopicService
from ..services.session_service import SessionService
from ..payments.payment_service import PaymentService
from ..utils.constants import (
    TOPIC_MODES, SESSION_MODE, REACTION_20_MODE, REACTION_30_MODE,
    PAID_MODE, ADMIN_COMMANDS
)
from ..utils.formatters import format_admin_stats, format_topic_list
from ..utils.validators import validate_topic_id, validate_amount
from ..utils.admin_check import admin_only
import config

logger = logging.getLogger(__name__)

class AdminHandlers:
    """Handles all admin-related commands and interactions."""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.topic_service = TopicService(db_manager)
        self.session_service = SessionService(db_manager)
        self.payment_service = PaymentService(db_manager)
    
    async def admin_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Display main admin menu with current group/topic status."""
        try:
            if not await admin_only(update, context):
                return
            
            chat_id = update.effective_chat.id
            user_id = update.effective_user.id
            
            # Get current group/topic info
            group_info = await self.db_manager.get_group(chat_id)
            if not group_info:
                await self.db_manager.add_group(chat_id, update.effective_chat.title or "Unknown")
                group_info = await self.db_manager.get_group(chat_id)
            
            # Build admin menu
            keyboard = [
                [
                    InlineKeyboardButton("📊 Group Stats", callback_data="admin_stats"),
                    InlineKeyboardButton("🎯 Topics", callback_data="admin_topics")
                ],
                [
                    InlineKeyboardButton("💰 Payment Settings", callback_data="admin_payments"),
                    InlineKeyboardButton("🚫 Ban Management", callback_data="admin_bans")
                ],
                [
                    InlineKeyboardButton("📋 Sessions", callback_data="admin_sessions"),
                    InlineKeyboardButton("⚙️ Bot Settings", callback_data="admin_settings")
                ],
                [
                    InlineKeyboardButton("📖 Logs", callback_data="admin_logs"),
                    InlineKeyboardButton("🏆 Leaderboard", callback_data="admin_leaderboard")
                ]
            ]
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            stats_text = await format_admin_stats(self.db_manager, chat_id)
            
            # Get current settings
            fine_amount = group_info.get('fine_amount', config.DEFAULT_FINE_AMOUNT)
            drop_payment = group_info.get('drop_payment_amount', config.DEFAULT_DROP_PAYMENT)
            max_drops = group_info.get('max_drops_per_session', config.MAX_DROPS_PER_SESSION)
            
            message = f"""
🔧 **Admin Control Panel**

**Group:** {update.effective_chat.title}
**Mode:** {group_info.get('mode', 'session')}
**Status:** {'🟢 Active' if group_info.get('active', True) else '🔴 Inactive'}

**Current Settings:**
• Fine Amount: ${fine_amount:.2f}
• Drop Payment: ${drop_payment:.2f}
• Max Drops/Session: {max_drops}

{stats_text}

Select an option below:
            """
            
            await update.message.reply_text(
                message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in admin_menu: {e}")
            await update.message.reply_text("❌ Error loading admin menu.")
    
    async def set_fine_amount(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /setfine command."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/setfine <amount_usd>`\n\nExample: `/setfine 5.00`",
                    parse_mode='Markdown'
                )
                return
            
            try:
                amount = float(context.args[0])
                if not validate_amount(amount):
                    raise ValueError("Invalid amount")
            except ValueError:
                await update.message.reply_text("❌ Invalid amount format.")
                return
            
            chat_id = update.effective_chat.id
            
            # Update group fine amount
            await self.db_manager.update_group_settings(chat_id, {'fine_amount': amount})
            
            await update.message.reply_text(
                f"✅ Fine amount set to **${amount:.2f}**",
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in set_fine_amount: {e}")
            await update.message.reply_text("❌ Error setting fine amount.")
    
    async def set_drop_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /setdroppayment command."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/setdroppayment <amount_usd>`\n\nExample: `/setdroppayment 6.00`",
                    parse_mode='Markdown'
                )
                return
            
            try:
                amount = float(context.args[0])
                if not validate_amount(amount):
                    raise ValueError("Invalid amount")
            except ValueError:
                await update.message.reply_text("❌ Invalid amount format.")
                return
            
            chat_id = update.effective_chat.id
            
            # Update group drop payment amount
            await self.db_manager.update_group_settings(chat_id, {'drop_payment_amount': amount})
            
            await update.message.reply_text(
                f"✅ Paid drop amount set to **${amount:.2f}**",
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in set_drop_payment: {e}")
            await update.message.reply_text("❌ Error setting drop payment amount.")
    
    async def set_max_drops(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /setmaxdrops command."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/setmaxdrops <number>`\n\nExample: `/setmaxdrops 2`",
                    parse_mode='Markdown'
                )
                return
            
            try:
                max_drops = int(context.args[0])
                if max_drops < 1 or max_drops > 10:
                    raise ValueError("Invalid number")
            except ValueError:
                await update.message.reply_text("❌ Invalid number. Use 1-10.")
                return
            
            chat_id = update.effective_chat.id
            
            # Update group max drops per session
            await self.db_manager.update_group_settings(chat_id, {'max_drops_per_session': max_drops})
            
            await update.message.reply_text(
                f"✅ Max drops per session set to **{max_drops}**",
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in set_max_drops: {e}")
            await update.message.reply_text("❌ Error setting max drops.")
    
    async def set_session_timeout(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /setsessiontimeout command."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/setsessiontimeout <minutes>`\n\n"
                    "Examples:\n"
                    "• `/setsessiontimeout 60` - 1 hour timeout\n"
                    "• `/setsessiontimeout 120` - 2 hour timeout\n"
                    "• `/setsessiontimeout 0` - No timeout",
                    parse_mode='Markdown'
                )
                return
            
            try:
                timeout_minutes = int(context.args[0])
                if timeout_minutes < 0 or timeout_minutes > 1440:  # Max 24 hours
                    raise ValueError("Invalid timeout")
                
                timeout_seconds = timeout_minutes * 60
            except ValueError:
                await update.message.reply_text("❌ Invalid timeout. Use 0-1440 minutes.")
                return
            
            chat_id = update.effective_chat.id
            
            # Update group session timeout
            await self.db_manager.update_group_settings(chat_id, {'session_timeout': timeout_seconds})
            
            if timeout_minutes == 0:
                await update.message.reply_text(
                    "✅ Session timeout **disabled** (sessions won't auto-end)",
                    parse_mode='Markdown'
                )
            else:
                await update.message.reply_text(
                    f"✅ Session timeout set to **{timeout_minutes} minutes**",
                    parse_mode='Markdown'
                )
            
        except Exception as e:
            logger.error(f"Error in set_session_timeout: {e}")
            await update.message.reply_text("❌ Error setting session timeout.")
    
    async def admin_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /adminsettings command."""
        try:
            if not await admin_only(update, context):
                return
            
            chat_id = update.effective_chat.id
            group_info = await self.db_manager.get_group(chat_id)
            
            fine_amount = group_info.get('fine_amount', config.DEFAULT_FINE_AMOUNT)
            drop_amount = group_info.get('drop_payment_amount', config.DEFAULT_DROP_PAYMENT)
            max_drops = group_info.get('max_drops_per_session', config.MAX_DROPS_PER_SESSION)
            session_timeout = group_info.get('session_timeout', 3600)
            
            keyboard = [
                [
                    InlineKeyboardButton("💰 Set Fine", callback_data="set_fine"),
                    InlineKeyboardButton("🎯 Set Drop Price", callback_data="set_drop_payment")
                ],
                [
                    InlineKeyboardButton("📊 Max Drops", callback_data="set_max_drops"),
                    InlineKeyboardButton("⏰ Session Timeout", callback_data="set_timeout")
                ],
                [
                    InlineKeyboardButton("🏦 Payment Gateways", callback_data="gateway_settings"),
                    InlineKeyboardButton("📈 Analytics", callback_data="analytics_settings")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            timeout_text = f"{session_timeout // 60} minutes" if session_timeout > 0 else "Disabled"
            
            message = f"""
⚙️ **Bot Settings**

**Payment Settings:**
• Fine Amount: ${fine_amount:.2f}
• Paid Drop: ${drop_amount:.2f}

**Session Settings:**
• Max Drops/Session: {max_drops}
• Session Timeout: {timeout_text}

**Admin Commands:**
• `/setfine <amount>` - Set ban fine
• `/setdroppayment <amount>` - Set drop price
• `/setmaxdrops <number>` - Set max drops per session
• `/setsessiontimeout <minutes>` - Set session timeout

**Configured Admins:** {len(config.ADMIN_IDS)}

Select an option to configure:
            """
            
            await update.message.reply_text(
                message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in admin_settings: {e}")
            await update.message.reply_text("❌ Error loading admin settings.")
    
    # ... (rest of the methods remain the same but with admin_only checks added)