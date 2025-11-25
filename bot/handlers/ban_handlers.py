"""
Ban handlers for the engagement bot.
Handles ban management and payment workflows.
"""
 
import logging
from typing import Dict, Any, Optional
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..payments.payment_service import PaymentService
from ..services.notification_service import NotificationService
from ..utils.constants import BAN_REASONS, PAYMENT_GATEWAYS
from ..utils.formatters import format_ban_message, format_payment_options
from ..utils.validators import validate_ban_duration

logger = logging.getLogger(__name__)

class BanHandlers:
    """Handles all ban-related operations and payment workflows."""
    
    def __init__(self, db_manager: DatabaseManager, db_file: str):
        self.db_manager = db_manager
        self.payment_service = PaymentService(db_manager, db_file)
        self.notification_service = NotificationService(db_manager)
    
    async def ban_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /ban command."""
        try:
            if not await self._is_admin(update, context):
                await update.message.reply_text("❌ Admin access required.")
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/ban @username [reason] [duration_hours]`\n\n"
                    "Examples:\n"
                    "• `/ban @user spam` - Permanent ban for spam\n"
                    "• `/ban @user fake_engagement 24` - 24-hour ban\n"
                    "• `/ban @user` - Permanent ban (no reason)",
                    parse_mode='Markdown'
                )
                return
            
            # Parse arguments
            username = context.args[0].replace('@', '')
            reason = context.args[1] if len(context.args) > 1 else 'violation'
            duration_hours = None
            
            if len(context.args) > 2:
                try:
                    duration_hours = int(context.args[2])
                    if not validate_ban_duration(duration_hours):
                        raise ValueError("Invalid duration")
                except ValueError:
                    await update.message.reply_text("❌ Invalid duration. Use hours (1-8760).")
                    return
            
            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id
            
            # Find user by username
            try:
                # This is a simplified approach - in practice, you'd need to track users
                user_data = await self.db_manager.find_user_by_username(chat_id, username)
                if not user_data:
                    await update.message.reply_text(f"❌ User @{username} not found in database.")
                    return
                
                user_id = user_data['user_id']
                
            except Exception:
                await update.message.reply_text(f"❌ Could not find user @{username}.")
                return
            
            # Execute ban
            success = await self._execute_ban(
                chat_id, user_id, admin_id, reason, duration_hours, context
            )
            
            if success:
                duration_text = f" for {duration_hours} hours" if duration_hours else " permanently"
                await update.message.reply_text(
                    f"✅ User @{username} has been banned{duration_text}.\n"
                    f"Reason: {reason}",
                    parse_mode='Markdown'
                )
            else:
                await update.message.reply_text("❌ Failed to ban user.")
                
        except Exception as e:
            logger.error(f"Error in ban_user: {e}")
            await update.message.reply_text("❌ Error processing ban command.")
    
    async def unban_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /unban command."""
        try:
            if not await self._is_admin(update, context):
                await update.message.reply_text("❌ Admin access required.")
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/unban @username`",
                    parse_mode='Markdown'
                )
                return
            
            username = context.args[0].replace('@', '')
            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id
            
            # Find user
            user_data = await self.db_manager.find_user_by_username(chat_id, username)
            if not user_data:
                await update.message.reply_text(f"❌ User @{username} not found.")
                return
            
            user_id = user_data['user_id']
            
            # Execute unban
            success = await self._execute_unban(chat_id, user_id, admin_id, context)
            
            if success:
                await update.message.reply_text(f"✅ User @{username} has been unbanned.")
            else:
                await update.message.reply_text("❌ Failed to unban user or user was not banned.")
                
        except Exception as e:
            logger.error(f"Error in unban_user: {e}")
            await update.message.reply_text("❌ Error processing unban command.")
    
    async def handle_ban_appeal(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle ban appeal and payment workflow."""
        try:
            user_id = update.effective_user.id
            
            # Check if user is banned
            ban_info = await self.db_manager.get_active_ban(user_id)
            if not ban_info:
                await update.message.reply_text("❌ You are not currently banned.")
                return
            
            chat_id = ban_info['chat_id']
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
            
            # Show payment options
            keyboard = [
                [
                    InlineKeyboardButton("💳 Pay with Cryptomus", callback_data=f"pay_fine_cryptomus_{ban_info['ban_id']}"),
                    InlineKeyboardButton("💰 Pay with Heleket", callback_data=f"pay_fine_heleket_{ban_info['ban_id']}")
                ],
                [
                    InlineKeyboardButton("📄 View Ban Details", callback_data=f"ban_details_{ban_info['ban_id']}"),
                    InlineKeyboardButton("📊 Payment Status", callback_data=f"payment_status_{ban_info['ban_id']}")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            ban_message = format_ban_message(ban_info, fine_amount)
            
            await update.message.reply_text(
                ban_message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in handle_ban_appeal: {e}")
            await update.message.reply_text("❌ Error processing ban appeal.")
    
    async def process_fine_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE, ban_id: int, gateway: str) -> None:
        """Process fine payment for ban appeal."""
        try:
            user_id = update.effective_user.id
            
            # Get ban info
            ban_info = await self.db_manager.get_ban(ban_id)
            if not ban_info or ban_info['user_id'] != user_id:
                await update.callback_query.answer("❌ Invalid ban record.")
                return
            
            if ban_info['status'] != 'active':
                await update.callback_query.answer("❌ Ban is no longer active.")
                return
            
            chat_id = ban_info['chat_id']
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
            
            # Create payment
            payment_data = {
                'user_id': user_id,
                'chat_id': chat_id,
                'amount': fine_amount,
                'gateway': gateway,
                'purpose': 'fine',
                'reference_id': ban_id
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
💰 **Payment Created**

**Amount:** ${fine_amount:.2f}
**Gateway:** {gateway.title()}
**Payment ID:** {payment_info['payment_id']}

Click "Pay Now" to complete your payment.
After payment, you'll be automatically unbanned and receive a group invite link.

⏰ Payment expires in 30 minutes.
                """
                
                await update.callback_query.edit_message_text(
                    message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
                # Set up payment monitoring
                context.job_queue.run_once(
                    self._check_payment_status,
                    when=30,  # Check after 30 seconds
                    data={
                        'payment_id': payment_info['payment_id'],
                        'user_id': user_id,
                        'ban_id': ban_id
                    }
                )
                
            else:
                await update.callback_query.answer(f"❌ {payment_result['error']}")
                
        except Exception as e:
            logger.error(f"Error in process_fine_payment: {e}")
            await update.callback_query.answer("❌ Error creating payment.")
    
    async def _execute_ban(self, chat_id: int, user_id: int, admin_id: int, reason: str, 
                          duration_hours: Optional[int], context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Execute the ban process."""
        try:
            # Calculate expiry if temporary ban
            expires_at = None
            if duration_hours:
                expires_at = datetime.now() + timedelta(hours=duration_hours)
            
            # Create ban record
            ban_data = {
                'chat_id': chat_id,
                'user_id': user_id,
                'admin_id': admin_id,
                'reason': reason,
                'expires_at': expires_at.isoformat() if expires_at else None,
                'status': 'active'
            }
            
            ban_id = await self.db_manager.add_ban(**ban_data)
            
            # Kick user from chat
            try:
                await context.bot.ban_chat_member(chat_id, user_id)
                
                # If temporary ban, schedule unban
                if duration_hours:
                    context.job_queue.run_once(
                        self._auto_unban,
                        when=duration_hours * 3600,  # Convert to seconds
                        data={'chat_id': chat_id, 'user_id': user_id, 'ban_id': ban_id}
                    )
                    
            except Exception as e:
                logger.error(f"Error kicking user: {e}")
                # Continue with ban record even if kick fails
            
            # Send DM to banned user
            await self._send_ban_notification(user_id, ban_data, context)
            
            return True
            
        except Exception as e:
            logger.error(f"Error in _execute_ban: {e}")
            return False
    
    async def _execute_unban(self, chat_id: int, user_id: int, admin_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Execute the unban process."""
        try:
            # Update ban record
            success = await self.db_manager.update_ban_status(user_id, chat_id, 'lifted', admin_id)
            
            if success:
                # Unban user from chat
                try:
                    await context.bot.unban_chat_member(chat_id, user_id)
                except Exception as e:
                    logger.error(f"Error unbanning user: {e}")
                
                # Send unban notification
                await self._send_unban_notification(user_id, chat_id, context)
                
            return success
            
        except Exception as e:
            logger.error(f"Error in _execute_unban: {e}")
            return False
    
    async def _send_ban_notification(self, user_id: int, ban_data: Dict, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Send ban notification to user via DM."""
        try:
            chat_id = ban_data['chat_id']
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
            
            keyboard = [
                [InlineKeyboardButton("💰 Pay Fine to Appeal", callback_data="appeal_ban")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            message = f"""
🚫 **You have been banned**

**Group:** {group_info.get('name', 'Unknown') if group_info else 'Unknown'}
**Reason:** {ban_data['reason']}
**Type:** {'Temporary' if ban_data.get('expires_at') else 'Permanent'}

You can appeal this ban by paying a fine of **${fine_amount:.2f}**.

After payment, you'll be automatically unbanned and receive a group invite link.
            """
            
            await context.bot.send_message(
                chat_id=user_id,
                text=message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error sending ban notification: {e}")
    
    async def _send_unban_notification(self, user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Send unban notification to user via DM."""
        try:
            # Get group invite link
            try:
                invite_link = await context.bot.create_chat_invite_link(
                    chat_id,
                    member_limit=1,
                    expire_date=int((datetime.now() + timedelta(hours=24)).timestamp())
                )
                invite_url = invite_link.invite_link
            except Exception:
                invite_url = None
            
            message = "✅ **Ban Lifted**\n\nYour ban has been lifted. "
            
            if invite_url:
                keyboard = [[InlineKeyboardButton("🔗 Rejoin Group", url=invite_url)]]
                reply_markup = InlineKeyboardMarkup(keyboard)
                message += "Click the button below to rejoin the group."
            else:
                reply_markup = None
                message += "Please contact an admin for a new invite link."
            
            await context.bot.send_message(
                chat_id=user_id,
                text=message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error sending unban notification: {e}")
    
    async def _check_payment_status(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Check payment status and process unban if paid."""
        try:
            job_data = context.job.data
            payment_id = job_data['payment_id']
            user_id = job_data['user_id']
            ban_id = job_data['ban_id']
            
            # Check payment status
            payment_status = await self.payment_service.check_payment_status(payment_id)
            
            if payment_status['status'] == 'completed':
                # Process automatic unban
                ban_info = await self.db_manager.get_ban(ban_id)
                if ban_info and ban_info['status'] == 'active':
                    await self._execute_unban(
                        ban_info['chat_id'], 
                        user_id, 
                        None,  # System unban
                        context
                    )
                    
                    # Update ban record with payment info
                    await self.db_manager.update_ban(ban_id, {
                        'status': 'paid_appeal',
                        'payment_id': payment_id
                    })
                    
        except Exception as e:
            logger.error(f"Error checking payment status: {e}")
    
    async def _auto_unban(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Automatically unban user after temporary ban expires."""
        try:
            job_data = context.job.data
            chat_id = job_data['chat_id']
            user_id = job_data['user_id']
            ban_id = job_data['ban_id']
            
            # Execute unban
            await self._execute_unban(chat_id, user_id, None, context)
            
            # Update ban record
            await self.db_manager.update_ban(ban_id, {'status': 'expired'})
            
        except Exception as e:
            logger.error(f"Error in auto unban: {e}")
    
    async def _is_admin(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Check if user is admin."""
        try:
            chat_member = await context.bot.get_chat_member(
                update.effective_chat.id,
                update.effective_user.id
            )
            return chat_member.status in ['administrator', 'creator']
        except Exception:
            return False