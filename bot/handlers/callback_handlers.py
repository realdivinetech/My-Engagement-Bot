"""
Callback handlers for the engagement bot.
Handles all inline keyboard button callbacks.
"""
 
import logging
from typing import Dict, Any, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..services.session_service import SessionService
from ..services.topic_service import TopicService
from ..payments.payment_service import PaymentService
from ..handlers.ban_handlers import BanHandlers
from ..utils.constants import TOPIC_MODES, PAYMENT_GATEWAYS
from ..utils.formatters import format_admin_stats, format_topic_list, format_user_stats

logger = logging.getLogger(__name__)

class CallbackHandlers:
    """Handles all callback query interactions."""
    
    def __init__(self, db_manager: DatabaseManager, payment_service: PaymentService, db_file: str):
        self.db_manager = db_manager
        self.session_service = SessionService(db_manager)
        self.topic_service = TopicService(db_manager)
        self.payment_service = payment_service
        self.ban_handlers = BanHandlers(db_manager, db_file)
    
    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Main callback handler - routes callbacks based on data."""
        try:
            query = update.callback_query
            await query.answer()
            
            callback_data = query.data
            
            # Route based on callback data prefix
            if callback_data.startswith('admin_'):
                await self._handle_admin_callback(update, context, callback_data)
            elif callback_data.startswith('user_'):
                await self._handle_user_callback(update, context, callback_data)
            elif callback_data.startswith('payment_'):
                await self._handle_payment_callback(update, context, callback_data)
            elif callback_data.startswith('ban_'):
                await self._handle_ban_callback(update, context, callback_data)
            elif callback_data.startswith('topic_'):
                await self._handle_topic_callback(update, context, callback_data)
            elif callback_data.startswith('session_'):
                await self._handle_session_callback(update, context, callback_data)
            else:
                await self._handle_general_callback(update, context, callback_data)
                
        except Exception as e:
            logger.error(f"Error in handle_callback: {e}")
            await query.answer("❌ Error processing request.")
    
    async def _handle_admin_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle admin-related callbacks."""
        try:
            query = update.callback_query
            chat_id = update.effective_chat.id
            
            if callback_data == 'admin_stats':
                stats_text = await format_admin_stats(self.db_manager, chat_id)
                
                keyboard = [
                    [InlineKeyboardButton("🔄 Refresh", callback_data="admin_stats")],
                    [InlineKeyboardButton("⬅️ Back to Menu", callback_data="admin_menu")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📊 **Group Statistics**\n\n{stats_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'admin_topics':
                topics = await self.db_manager.get_group_topics(chat_id)
                topics_text = await format_topic_list(topics)
                
                keyboard = [
                    [
                        InlineKeyboardButton("➕ Add Topic", callback_data="add_topic"),
                        InlineKeyboardButton("✏️ Edit Topic", callback_data="edit_topic")
                    ],
                    [InlineKeyboardButton("⬅️ Back to Menu", callback_data="admin_menu")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📋 **Topic Management**\n\n{topics_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'admin_payments':
                group_info = await self.db_manager.get_group(chat_id)
                fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
                drop_amount = group_info.get('drop_payment_amount', 6.00) if group_info else 6.00
                
                keyboard = [
                    [
                        InlineKeyboardButton("💰 Set Fine", callback_data="set_fine"),
                        InlineKeyboardButton("🎯 Set Drop Price", callback_data="set_drop_payment")
                    ],
                    [
                        InlineKeyboardButton("📊 Payment History", callback_data="payment_history"),
                        InlineKeyboardButton("⏳ Pending Payments", callback_data="pending_payments")
                    ],
                    [InlineKeyboardButton("⬅️ Back to Menu", callback_data="admin_menu")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                message = f"""
💳 **Payment Settings**

**Current Rates:**
• Ban Fine: ${fine_amount:.2f}
• Paid Drop: ${drop_amount:.2f}

                **Available Gateways:**
• Cryptomus: {'✅' if context.bot_data.get('cryptomus_enabled') else '❌'}
• Heleket: {'✅' if context.bot_data.get('heleket_enabled') else '❌'}

Select an option to manage payments:
                """
                
                await query.edit_message_text(
                    message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'admin_bans':
                active_bans = await self.db_manager.get_active_bans(chat_id)
                
                keyboard = [
                    [
                        InlineKeyboardButton("📋 Active Bans", callback_data="view_active_bans"),
                        InlineKeyboardButton("📊 Ban History", callback_data="ban_history")
                    ],
                    [InlineKeyboardButton("⬅️ Back to Menu", callback_data="admin_menu")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                message = f"""
🚫 **Ban Management**

**Active Bans:** {len(active_bans)}
**Recent Appeals:** {await self._count_recent_appeals(chat_id)}

Select an option to manage bans:
                """
                
                await query.edit_message_text(
                    message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
        except Exception as e:
            logger.error(f"Error in _handle_admin_callback: {e}")
            await query.answer("❌ Error processing admin request.")
    
    async def _handle_user_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle user-related callbacks."""
        try:
            query = update.callback_query
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id
            
            if callback_data == 'user_stats':
                from ..services.reputation_service import ReputationService
                reputation_service = ReputationService(self.db_manager)
                
                user_stats = await reputation_service.get_user_reputation(chat_id, user_id)
                stats_text = await format_user_stats(user_stats) if user_stats else "No data available yet."
                
                keyboard = [
                    [
                        InlineKeyboardButton("🏆 Leaderboard", callback_data="user_leaderboard"),
                        InlineKeyboardButton("📈 History", callback_data="user_history")
                    ],
                    [InlineKeyboardButton("🔄 Refresh", callback_data="user_stats")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📊 **Your Statistics**\n\n{stats_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'user_leaderboard':
                from ..services.reputation_service import ReputationService
                from ..utils.formatters import format_leaderboard
                
                reputation_service = ReputationService(self.db_manager)
                leaderboard = await reputation_service.get_group_leaderboard(chat_id)
                leaderboard_text = await format_leaderboard(leaderboard, context.bot) if leaderboard else "No leaderboard data yet."
                
                keyboard = [
                    [
                        InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                        InlineKeyboardButton("🔄 Refresh", callback_data="user_leaderboard")
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"🏆 **Leaderboard**\n\n{leaderboard_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'user_history':
                drops = await self.db_manager.get_user_drops(chat_id, user_id, limit=5)
                
                if drops:
                    history_text = ""
                    for i, drop in enumerate(drops, 1):
                        status_emoji = "✅" if drop['status'] == 'accepted' else "⏳" if drop['status'] == 'pending' else "❌"
                        history_text += f"{i}. {status_emoji} {drop['twitter_handle'] or 'Unknown'} - {drop['created_at'][:10]}\n"
                else:
                    history_text = "No drops recorded yet."
                
                keyboard = [
                    [InlineKeyboardButton("📊 My Stats", callback_data="user_stats")],
                    [InlineKeyboardButton("🔄 Refresh", callback_data="user_history")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📈 **Your Recent Activity**\n\n{history_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
        except Exception as e:
            logger.error(f"Error in _handle_user_callback: {e}")
            await query.answer("❌ Error processing user request.")
    
    async def _handle_payment_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle payment-related callbacks."""
        try:
            query = update.callback_query
            user_id = update.effective_user.id
            
            if callback_data.startswith('pay_fine_'):
                # Extract gateway and ban_id from callback data
                parts = callback_data.split('_')
                gateway = parts[2]
                ban_id = int(parts[3])
                
                await self.ban_handlers.process_fine_payment(update, context, ban_id, gateway)
                
            elif callback_data.startswith('buy_drop'):
                # Handle paid drop purchase
                chat_id = update.effective_chat.id
                topic_id = None
                
                if '_' in callback_data and len(callback_data.split('_')) > 2:
                    topic_id = int(callback_data.split('_')[2])
                
                group_info = await self.db_manager.get_group(chat_id)
                drop_amount = group_info.get('drop_payment_amount', 6.00) if group_info else 6.00
                
                keyboard = [
                    [
                        InlineKeyboardButton("💳 Cryptomus", callback_data=f"pay_drop_cryptomus_{topic_id or 0}"),
                        InlineKeyboardButton("💰 Heleket", callback_data=f"pay_drop_heleket_{topic_id or 0}")
                    ],
                    [InlineKeyboardButton("❌ Cancel", callback_data="cancel_payment")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"💰 **Purchase Drop Permission**\n\n"
                    f"Price: ${drop_amount:.2f}\n"
                    f"Choose payment method:",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            elif callback_data.startswith('pay_drop_'):
                # Process drop payment
                parts = callback_data.split('_')
                gateway = parts[2]
                topic_id = int(parts[3]) if parts[3] != '0' else None
                
                await self._process_drop_payment(update, context, gateway, topic_id)
                
            elif callback_data.startswith('check_payment_'):
                payment_id = callback_data.split('_')[2]
                
                payment_status = await self.payment_service.check_payment_status(payment_id)
                
                if payment_status['status'] == 'completed':
                    await query.edit_message_text(
                        "✅ **Payment Confirmed**\n\nYour payment has been processed successfully!",
                        parse_mode='Markdown'
                    )
                elif payment_status['status'] == 'pending':
                    keyboard = [[InlineKeyboardButton("🔄 Check Again", callback_data=f"check_payment_{payment_id}")]]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    await query.edit_message_text(
                        "⏳ **Payment Pending**\n\nYour payment is still being processed. Please wait...",
                        reply_markup=reply_markup,
                        parse_mode='Markdown'
                    )
                else:
                    await query.edit_message_text(
                        "❌ **Payment Failed**\n\nPlease try again or contact support.",
                        parse_mode='Markdown'
                    )
                    
        except Exception as e:
            logger.error(f"Error in _handle_payment_callback: {e}")
            await query.answer("❌ Error processing payment request.")
    
    async def _handle_ban_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle ban-related callbacks."""
        try:
            query = update.callback_query
            
            if callback_data == 'appeal_ban':
                await self.ban_handlers.handle_ban_appeal(update, context)
                
            elif callback_data.startswith('ban_details_'):
                ban_id = int(callback_data.split('_')[2])
                ban_info = await self.db_manager.get_ban(ban_id)
                
                if ban_info:
                    message = f"""
🚫 **Ban Details**

**Reason:** {ban_info['reason']}
**Date:** {ban_info['created_at'][:10]}
**Type:** {'Temporary' if ban_info.get('expires_at') else 'Permanent'}
**Status:** {ban_info['status'].title()}
                    """
                    
                    keyboard = [[InlineKeyboardButton("💰 Pay Fine", callback_data="appeal_ban")]]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    await query.edit_message_text(
                        message,
                        reply_markup=reply_markup,
                        parse_mode='Markdown'
                    )
                    
        except Exception as e:
            logger.error(f"Error in _handle_ban_callback: {e}")
            await query.answer("❌ Error processing ban request.")
    
    async def _handle_topic_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle topic-related callbacks."""
        try:
            query = update.callback_query
            chat_id = update.effective_chat.id
            
            if callback_data == 'add_topic':
                await query.edit_message_text(
                    "➕ **Add New Topic**\n\n"
                    "To add a topic:\n"
                    "1. Create the topic in your group\n"
                    "2. Use `/settopicmode <topic_id> <mode>`\n"
                    "3. Bot will automatically detect and configure it\n\n"
                    f"Available modes: {', '.join(TOPIC_MODES)}",
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'refresh_topics':
                topics = await self.db_manager.get_group_topics(chat_id)
                topics_text = await format_topic_list(topics)
                
                keyboard = [
                    [
                        InlineKeyboardButton("➕ Add Topic", callback_data="add_topic"),
                        InlineKeyboardButton("✏️ Edit Topic", callback_data="edit_topic")
                    ],
                    [InlineKeyboardButton("🔄 Refresh", callback_data="refresh_topics")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📋 **Topic Management**\n\n{topics_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
        except Exception as e:
            logger.error(f"Error in _handle_topic_callback: {e}")
            await query.answer("❌ Error processing topic request.")
    
    async def _handle_session_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle session-related callbacks."""
        try:
            query = update.callback_query
            chat_id = update.effective_chat.id
            
            if callback_data == 'start_session':
                topic_id = getattr(update.effective_message, 'message_thread_id', None)
                
                success = await self.session_service.start_session(chat_id, update.effective_user.id, topic_id)
                
                if success:
                    await query.edit_message_text(
                        "✅ **Session Started**\n\nUsers can now drop their links!",
                        parse_mode='Markdown'
                    )
                else:
                    await query.answer("❌ Failed to start session.")
                    
            elif callback_data == 'end_session':
                topic_id = getattr(update.effective_message, 'message_thread_id', None)
                
                success = await self.session_service.end_session(chat_id, update.effective_user.id, topic_id)
                
                if success:
                    await query.edit_message_text(
                        "🔚 **Session Ended**\n\nNo more drops accepted.",
                        parse_mode='Markdown'
                    )
                else:
                    await query.answer("❌ Failed to end session.")
                    
        except Exception as e:
            logger.error(f"Error in _handle_session_callback: {e}")
            await query.answer("❌ Error processing session request.")
    
    async def _handle_general_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str) -> None:
        """Handle general callbacks."""
        try:
            query = update.callback_query
            
            if callback_data == 'cancel_payment':
                await query.edit_message_text(
                    "❌ **Payment Cancelled**\n\nYou can start a new payment anytime.",
                    parse_mode='Markdown'
                )
                
            elif callback_data == 'show_manual':
                # This would redirect to the manual handler
                await query.answer("Opening manual...")
                
            elif callback_data == 'show_rules':
                # This would redirect to the rules handler
                await query.answer("Opening rules...")
                
        except Exception as e:
            logger.error(f"Error in _handle_general_callback: {e}")
            await query.answer("❌ Error processing request.")
    
    async def _process_drop_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE, gateway: str, topic_id: Optional[int]) -> None:
        """Process payment for paid drop permission."""
        try:
            query = update.callback_query
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id
            
            group_info = await self.db_manager.get_group(chat_id)
            drop_amount = group_info.get('drop_payment_amount', 6.00) if group_info else 6.00
            
            # Create payment
            payment_data = {
                'user_id': user_id,
                'chat_id': chat_id,
                'amount': drop_amount,
                'gateway': gateway,
                'purpose': 'drop_permission',
                'reference_id': topic_id
            }
            
            payment_result = await self.payment_service.create_payment(payment_data)
            
            if payment_result['success']:
                payment_info = payment_result['payment']
                
                keyboard = [
                    [InlineKeyboardButton("💳 Pay Now", url=payment_info['payment_url'])],
                    [
                        InlineKeyboardButton("🔄 Check Status", callback_data=f"check_payment_{payment_info['payment_id']}"),
                        InlineKeyboardButton("❌ Cancel", callback_data="cancel_payment")
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                message = f"""
💰 **Drop Payment Created**

**Amount:** ${drop_amount:.2f}
**Gateway:** {gateway.title()}
**Payment ID:** {payment_info['payment_id']}

After payment, you'll receive drop permission for this session.

⏰ Payment expires in 30 minutes.
                """
                
                await query.edit_message_text(
                    message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
            else:
                await query.answer(f"❌ {payment_result['error']}")
                
        except Exception as e:
            logger.error(f"Error in _process_drop_payment: {e}")
            await query.answer("❌ Error creating payment.")
    
    async def _count_recent_appeals(self, chat_id: int) -> int:
        """Count recent ban appeals."""
        try:
            # This would count appeals in the last 24 hours
            appeals = await self.db_manager.get_recent_appeals(chat_id, hours=24)
            return len(appeals) if appeals else 0
        except Exception:
            return 0