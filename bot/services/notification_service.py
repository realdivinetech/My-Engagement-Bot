"""
Notification service for the engagement bot.
Handles DM notifications and alerts.
"""

import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError
from ..database.db_manager import DatabaseManager
from ..utils.formatters import format_notification_message
from ..utils.messaging import safe_send_dm

logger = logging.getLogger(__name__)

class NotificationService:
    """Handles all notification and messaging operations."""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
    
    async def send_ban_notification(self, bot: Bot, user_id: int, ban_data: Dict[str, Any]) -> bool:
        """Send ban notification to user via DM."""
        try:
            chat_id = ban_data['chat_id']
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
            
            keyboard = [
                [InlineKeyboardButton("💰 Pay Fine to Appeal", callback_data=f"appeal_ban_{ban_data['ban_id']}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            expires_text = ""
            if ban_data.get('expires_at'):
                expires_text = f"\n**Duration:** Until {ban_data['expires_at'][:16]}"
            
            message = f"""
🚫 **You have been banned**

**Group:** {group_info.get('name', 'Unknown') if group_info else 'Unknown'}
**Reason:** {ban_data['reason']}{expires_text}

You can appeal this ban by paying a fine of **${fine_amount:.2f}**.

After successful payment:
• Your ban will be automatically lifted
• You'll receive a new group invite link
• Your access will be fully restored

Click the button below to start the appeal process.
            """
            
            try:
                await bot.send_message(
                    chat_id=user_id,
                    text=message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            except TelegramError:
                await safe_send_dm(
                    bot,
                    user_id,
                    message,
                    group_id=ban_data.get('chat_id'),
                    mention_username=f"@{ban_data.get('username')}" if ban_data.get('username') else None,
                    parse_mode='Markdown'
                )
            
            logger.info(f"Ban notification sent to user {user_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send ban notification to user {user_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending ban notification: {e}")
            return False
    
    async def send_unban_notification(self, bot: Bot, user_id: int, chat_id: int, invite_link: Optional[str] = None) -> bool:
        """Send unban notification with invite link."""
        try:
            message = "✅ **Ban Lifted**\n\nYour ban has been successfully lifted!"
            
            if invite_link:
                keyboard = [[InlineKeyboardButton("🔗 Rejoin Group", url=invite_link)]]
                reply_markup = InlineKeyboardMarkup(keyboard)
                message += "\n\nClick the button below to rejoin the group."
            else:
                reply_markup = None
                message += "\n\nPlease contact an admin for a new invite link."
            
            try:
                await bot.send_message(
                    chat_id=user_id,
                    text=message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            except TelegramError:
                await safe_send_dm(
                    bot,
                    user_id,
                    message,
                    group_id=chat_id,
                    parse_mode='Markdown'
                )
            
            logger.info(f"Unban notification sent to user {user_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send unban notification to user {user_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending unban notification: {e}")
            return False
    
    async def send_payment_confirmation(self, bot: Bot, user_id: int, payment_data: Dict[str, Any]) -> bool:
        """Send payment confirmation notification."""
        try:
            purpose = payment_data.get('purpose', 'payment')
            amount = payment_data.get('amount', 0)
            
            if purpose == 'fine':
                message = f"""
✅ **Fine Payment Confirmed**

**Amount:** ${amount:.2f}
**Payment ID:** {payment_data.get('payment_id', 'Unknown')}

Your ban has been lifted and you can now rejoin the group.
                """
            elif purpose == 'drop_permission':
                message = f"""
✅ **Drop Permission Purchased**

**Amount:** ${amount:.2f}
**Payment ID:** {payment_data.get('payment_id', 'Unknown')}

You can now drop your link in the current session.
                """
            else:
                message = f"""
✅ **Payment Confirmed**

**Amount:** ${amount:.2f}
**Payment ID:** {payment_data.get('payment_id', 'Unknown')}

Your payment has been processed successfully.
                """
            
            reply_markup = None  # Define explicitly or construct based on payment_data
            
            try:
                await bot.send_message(
                    chat_id=user_id,
                    text=message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            except TelegramError:
                await safe_send_dm(
                    bot,
                    user_id,
                    message,
                    parse_mode='Markdown'
                )
            
            logger.info(f"Payment confirmation sent to user {user_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send payment confirmation to user {user_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending payment confirmation: {e}")
            return False
    
    async def send_session_notification(self, bot: Bot, chat_id: int, session_data: Dict[str, Any], topic_id: Optional[int] = None) -> bool:
        """Send session start/end notifications."""
        try:
            session_type = session_data.get('type', 'start')  # 'start' or 'end'
            
            if session_type == 'start':
                message = """
🚀 **Session Started**

Drop your X/Twitter links now!

**Rules:**
• Share genuine content only
• Engage with others' posts
• Follow community guidelines
                """
            else:
                message = """
🔚 **Session Ended**

Thank you for participating!

• Check your points with /points
• Wait for the next session announcement
                """
            
            if topic_id:
                await bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=topic_id,
                    text=message,
                    parse_mode='Markdown'
                )
            else:
                await bot.send_message(
                    chat_id=chat_id,
                    text=message,
                    parse_mode='Markdown'
                )
            
            logger.info(f"Session {session_type} notification sent to chat {chat_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send session notification to chat {chat_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending session notification: {e}")
            return False
    
    async def send_drop_rejection_notification(self, bot: Bot, user_id: int, rejection_reason: str, requirements: Optional[Dict] = None) -> bool:
        """Send drop rejection notification with requirements."""
        try:
            message = f"""
❌ **Drop Rejected**

**Reason:** {rejection_reason}
            """
            
            if requirements:
                if 'reactions_needed' in requirements:
                    message += f"\n\n**Requirements:**\n• Need {requirements['reactions_needed']} more reactions"
                
                if 'payment_required' in requirements:
                    keyboard = [[InlineKeyboardButton("💰 Buy Drop Permission", callback_data="buy_drop")]]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    message += f"\n\n**Payment Required:**\n• Price: ${requirements['payment_amount']:.2f}"
                else:
                    reply_markup = None
            else:
                reply_markup = None
            
            await safe_send_dm(
                bot,
                user_id,
                message,
                parse_mode='Markdown'
            )
            
            logger.info(f"Drop rejection notification sent to user {user_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send drop rejection notification to user {user_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending drop rejection notification: {e}")
            return False
    
    async def send_admin_alert(self, bot: Bot, admin_ids: List[int], alert_data: Dict[str, Any]) -> int:
        """Send alerts to admins."""
        try:
            alert_type = alert_data.get('type', 'general')
            message = format_notification_message(alert_data)
            
            sent_count = 0
            
            for admin_id in admin_ids:
                try:
                    await bot.send_message(
                        chat_id=admin_id,
                        text=message,
                        parse_mode='Markdown'
                    )
                    sent_count += 1
                except TelegramError as e:
                    logger.warning(f"Failed to send alert to admin {admin_id}: {e}")
                    continue
            
            logger.info(f"Admin alert sent to {sent_count}/{len(admin_ids)} admins")
            return sent_count
            
        except Exception as e:
            logger.error(f"Error sending admin alerts: {e}")
            return 0
    
    async def send_payment_reminder(self, bot: Bot, user_id: int, payment_data: Dict[str, Any]) -> bool:
        """Send payment reminder for pending payments."""
        try:
            payment_id = payment_data.get('payment_id')
            amount = payment_data.get('amount', 0)
            purpose = payment_data.get('purpose', 'payment')
            created_at = payment_data.get('created_at', '')
            
            keyboard = [
                [InlineKeyboardButton("💳 Complete Payment", callback_data=f"check_payment_{payment_id}")],
                [InlineKeyboardButton("❌ Cancel Payment", callback_data="cancel_payment")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            purpose_text = {
                'fine': 'ban appeal',
                'drop_permission': 'drop permission',
            }.get(purpose, purpose)
            
            message = f"""
⏰ **Payment Reminder**

You have a pending payment for **{purpose_text}**.

**Amount:** ${amount:.2f}
**Payment ID:** {payment_id}
**Created:** {created_at[:16]}

⚠️ This payment will expire soon. Complete it now to avoid losing your spot.
            """
            
            await bot.send_message(
                chat_id=user_id,
                text=message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
            logger.info(f"Payment reminder sent to user {user_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"Failed to send payment reminder to user {user_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending payment reminder: {e}")
            return False
    
    async def send_bulk_notification(self, bot: Bot, user_ids: List[int], message: str, keyboard: Optional[InlineKeyboardMarkup] = None) -> int:
        """Send bulk notifications to multiple users."""
        try:
            sent_count = 0
            
            for user_id in user_ids:
                try:
                    await bot.send_message(
                        chat_id=user_id,
                        text=message,
                        reply_markup=keyboard,
                        parse_mode='Markdown'
                    )
                    sent_count += 1
                    
                    # Small delay to avoid rate limiting
                    import asyncio
                    await asyncio.sleep(0.1)
                    
                except TelegramError as e:
                    logger.warning(f"Failed to send bulk notification to user {user_id}: {e}")
                    continue
            
            logger.info(f"Bulk notification sent to {sent_count}/{len(user_ids)} users")
            return sent_count
            
        except Exception as e:
            logger.error(f"Error sending bulk notifications: {e}")
            return 0
    
    async def schedule_reminder(self, bot: Bot, user_id: int, reminder_data: Dict[str, Any], delay_minutes: int) -> bool:
        """Schedule a reminder notification."""
        try:
            # This would integrate with a job scheduler
            # For now, we'll just log the intention
            logger.info(f"Reminder scheduled for user {user_id} in {delay_minutes} minutes")
            
            # In a real implementation, you'd use something like:
            # - APScheduler
            # - Celery
            # - Redis with TTL
            # - Database with scheduled tasks
            
            return True
            
        except Exception as e:
            logger.error(f"Error scheduling reminder: {e}")
            return False
