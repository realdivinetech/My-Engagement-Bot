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
    PAID_MODE, ADMIN_COMMANDS, DEFAULT_LINKS_COUNT, MIN_LINKS_COUNT, MAX_LINKS_COUNT
)
from ..utils.formatters import format_admin_stats, format_topic_list
from ..utils.validators import validate_topic_id, validate_amount
from ..utils.admin_check import admin_only, admin_only_dm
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
            # Admin menu must be opened in bot DM only
            if not await admin_only_dm(update, context):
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
    
    async def handle_topics_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /topics command - show topic management interface."""
        try:
            if not await admin_only(update, context):
                return
            
            chat_id = update.effective_chat.id
            
            # Get all topics for this group
            topics = await self.db_manager.get_group_topics(chat_id)
            
            if not topics:
                await update.message.reply_text(
                    "📋 **No Topics Found**\n\n"
                    "This group doesn't have any topics yet. Topics are created automatically "
                    "when users post in forum threads.\n\n"
                    "**Available Commands:**\n"
                    "• `/settopicmode <topic_id> <mode>` - Set topic mode\n"
                    "• `/setlinkscount <topic_id> <count>` - Set required reactions for links mode\n"
                    "• `/setsignout <topic_id>` - Set as signout topic",
                    parse_mode='Markdown'
                )
                return
            
            # Build topics list with current configuration
            topics_text = "📋 **Topics Configuration:**\n\n"
            
            for topic in topics:
                topic_id = topic.get('topic_id')
                topic_name = topic.get('topic_name', f'Topic {topic_id}')
                mode = topic.get('mode', 'session')
                approved = topic.get('approved', False)
                
                # Parse links count from mode
                links_count = None
                if mode.startswith('links:'):
                    try:
                        links_count = int(mode.split(':')[1])
                    except:
                        links_count = DEFAULT_LINKS_COUNT
                
                status_emoji = "✅" if approved else "⏳"
                mode_text = mode
                if links_count:
                    mode_text = f"Links Mode ({links_count} reactions required)"
                elif mode == 'session':
                    mode_text = "Session Mode"
                
                topics_text += f"{status_emoji} **{topic_name}** (ID: {topic_id})\n"
                topics_text += f"   Mode: {mode_text}\n"
                topics_text += f"   Status: {'Approved' if approved else 'Pending Approval'}\n\n"
            
            topics_text += "**Management Commands:**\n"
            topics_text += "• `/settopicmode <topic_id> session` - Set to session mode\n"
            topics_text += "• `/settopicmode <topic_id> links` - Set to links mode\n"
            topics_text += f"• `/setlinkscount <topic_id> <count>` - Set reaction count ({MIN_LINKS_COUNT}-{MAX_LINKS_COUNT})\n"
            topics_text += "• `/setsignout <topic_id>` - Set as signout topic\n\n"
            topics_text += "**Examples:**\n"
            topics_text += "• `/setlinkscount 123 25` - Require 25 reactions\n"
            topics_text += "• `/setlinkscount 456 50` - Require 50 reactions"
            
            await update.message.reply_text(topics_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Error in handle_topics_command: {e}")
            await update.message.reply_text("❌ Error loading topics list.")
    
    async def set_topic_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /settopicmode command."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 2:
                await update.message.reply_text(
                    "**Usage:** `/settopicmode <topic_id> <mode>`\n\n"
                    "**Available Modes:**\n"
                    "• `session` - Users can drop links during active sessions\n"
                    "• `links` - Users must get reactions before dropping links\n\n"
                    "**Examples:**\n"
                    "• `/settopicmode 123 session`\n"
                    "• `/settopicmode 123 links`\n\n"
                    "**Note:** After setting links mode, use `/setlinkscount` to specify reaction count.",
                    parse_mode='Markdown'
                )
                return
            
            try:
                topic_id = int(context.args[0])
                mode = context.args[1].lower()
            except ValueError:
                await update.message.reply_text("❌ Invalid topic ID. Must be a number.")
                return
            
            if mode not in ['session', 'links']:
                await update.message.reply_text(
                    "❌ Invalid mode. Use `session` or `links`.",
                    parse_mode='Markdown'
                )
                return
            
            chat_id = update.effective_chat.id
            
            # Check if topic exists
            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                await update.message.reply_text(f"❌ Topic {topic_id} not found in this group.")
                return
            
            # Set the mode
            if mode == 'session':
                await self.topic_service.set_topic_mode(topic_id, chat_id, 'session')
                await update.message.reply_text(
                    f"✅ Topic **{topic_id}** set to **Session Mode**\n\n"
                    "Users can now drop links during active sessions.",
                    parse_mode='Markdown'
                )
            else:  # links mode
                # Get current links count or use default
                current_mode = topic.get('mode', '')
                links_count = DEFAULT_LINKS_COUNT
                if current_mode.startswith('links:'):
                    try:
                        links_count = int(current_mode.split(':')[1])
                    except:
                        links_count = DEFAULT_LINKS_COUNT
                
                new_mode = f"links:{links_count}"
                await self.topic_service.set_topic_mode(topic_id, chat_id, new_mode)
                await update.message.reply_text(
                    f"✅ Topic **{topic_id}** set to **Links Mode**\n\n"
                    f"Users need **{links_count} reactions** before they can drop links.\n\n"
                    f"Use `/setlinkscount {topic_id} <number>` to change the reaction count.",
                    parse_mode='Markdown'
                )
            
        except Exception as e:
            logger.error(f"Error in set_topic_mode: {e}")
            await update.message.reply_text("❌ Error setting topic mode.")
    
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
    
    async def pending_payments(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /pendingpayments command."""
        try:
            if not await admin_only(update, context):
                return
            
            # Get pending payments
            payments = await self.db_manager.get_pending_payments()
            
            if not payments:
                await update.message.reply_text(
                    "💰 **No Pending Payments**\n\n"
                    "All payments have been processed or there are no payments yet.",
                    parse_mode='Markdown'
                )
                return
            
            payments_text = "💰 **Pending Payments:**\n\n"
            
            for payment in payments:
                user_id = payment.get('user_id')
                amount = payment.get('amount', 0)
                currency = payment.get('currency', 'USD')
                purpose = payment.get('purpose', 'Unknown')
                created_at = payment.get('created_at', 'Unknown')
                
                payments_text += f"**User:** {user_id}\n"
                payments_text += f"**Amount:** {amount:.2f} {currency}\n"
                payments_text += f"**Purpose:** {purpose}\n"
                payments_text += f"**Created:** {created_at}\n\n"
            
            await update.message.reply_text(payments_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Error in pending_payments: {e}")
            await update.message.reply_text("❌ Error loading pending payments.")
    
    async def payment_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /paymentsettings command."""
        try:
            if not await admin_only(update, context):
                return
            
            chat_id = update.effective_chat.id
            group_info = await self.db_manager.get_group(chat_id)
            
            fine_amount = group_info.get('fine_amount', config.DEFAULT_FINE_AMOUNT)
            drop_amount = group_info.get('drop_payment_amount', config.DEFAULT_DROP_PAYMENT)
            
            settings_text = f"""
💰 **Payment Settings**

**Current Configuration:**
• Fine Amount: ${fine_amount:.2f}
• Paid Drop: ${drop_amount:.2f}

**Available Commands:**
• `/setfine <amount>` - Set ban fine amount
• `/setdroppayment <amount>` - Set paid drop amount
• `/setupgateway` - Configure payment gateway
• `/viewgateways` - View configured gateways
• `/togglegateway <name>` - Enable/disable gateway
• `/deletegateway <name>` - Remove gateway

**Gateway Management:**
Use `/setupgateway` to configure Cryptomus or Heleket payment gateways.
            """
            
            await update.message.reply_text(settings_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Error in payment_settings: {e}")
            await update.message.reply_text("❌ Error loading payment settings.")