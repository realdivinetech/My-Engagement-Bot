"""
Ban service for the engagement bot.
Orchestrates ban workflow and payment processing.
"""


import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta, timezone
from telegram import Bot

from ..database.db_manager import DatabaseManager
from ..payments.payment_service import PaymentService
from ..services.notification_service import NotificationService
from ..utils.constants import BAN_REASONS
from ..utils.validators import validate_ban_duration

logger = logging.getLogger(__name__)

class BanService:
    """Orchestrates the complete ban workflow including payments."""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.payment_service = PaymentService(db_manager)
        self.notification_service = NotificationService(db_manager)
    
    async def execute_ban(self, bot: Bot, chat_id: int, user_id: int, admin_id: int,
                         reason: str, duration_days: Optional[int] = None) -> Dict[str, Any]:
        """Execute complete ban workflow.

        Breaking change: `duration_days` is in days (int) — callers must pass days, not hours.

        Args:
            bot: Telegram `Bot` instance.
            chat_id: Target chat id.
            user_id: Target user id.
            admin_id: Admin who initiated the ban (may be None for system).
            reason: Reason string for ban record.
            duration_days: Optional number of days for a temporary ban (1-366).

        Notes:
        - The function validates `duration_days` (converted to a "{N}d" string) via
          `validate_ban_duration` to enforce allowed ranges (Telegram bounds: minimum ~30s, maximum 366 days).
        - Any computed expiry times are UTC-aware datetimes before being stored or converted to timestamps.
        """
        try:
            # Calculate expiry if temporary ban
            expires_at = None
            if duration_days is not None:
                # Validate duration (use validator which accepts formats like '7d')
                try:
                    dur_str = f"{int(duration_days)}d"
                except Exception:
                    raise ValueError("duration_days must be an integer number of days")

                if not validate_ban_duration(dur_str):
                    raise ValueError("Invalid duration_days; must be between 1 and 366 days")

                # Use aware UTC datetime
                expires_at = datetime.now(timezone.utc) + timedelta(days=int(duration_days))
            
            # Create ban record
            ban_data = {
                'chat_id': chat_id,
                'user_id': user_id,
                'admin_id': admin_id,
                'reason': reason,
                'expires_at': expires_at.isoformat() if expires_at else None,
                'status': 'active',
                'created_at': datetime.now(timezone.utc).isoformat()
            }
            
            ban_id = await self.db_manager.add_ban(**ban_data)
            ban_data['ban_id'] = ban_id
            
            # Kick user from chat
            kick_success = await self._kick_user_from_chat(bot, chat_id, user_id)
            
            # Send ban notification to user
            notification_success = await self.notification_service.send_ban_notification(
                bot, user_id, ban_data
            )
            
            # Log ban action
            await self.db_manager.log_admin_action(
                chat_id, admin_id, 'ban', {
                    'target_user_id': user_id,
                    'reason': reason,
                    'duration_days': duration_days,
                    'ban_id': ban_id
                }
            )
            
            logger.info(f"Ban executed: user {user_id} in chat {chat_id} by admin {admin_id}")
            
            return {
                'success': True,
                'ban_id': ban_id,
                'kick_success': kick_success,
                'notification_success': notification_success
            }
            
        except Exception as e:
            logger.error(f"Error executing ban: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    async def process_ban_appeal(self, bot: Bot, user_id: int, gateway: str) -> Dict[str, Any]:
        """Process ban appeal payment."""
        try:
            # Get active ban
            ban_info = await self.db_manager.get_active_ban(user_id)
            if not ban_info:
                return {
                    'success': False,
                    'error': 'No active ban found'
                }
            
            chat_id = ban_info['chat_id']
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get('fine_amount', 5.00) if group_info else 5.00
            
            # Create payment
            payment_result = await self.payment_service.create_payment(
                user_id=user_id,
                amount=fine_amount,
                gateway=gateway,
                purpose='fine',
                chat_id=chat_id
            )
            
            if payment_result['success']:
                # Update ban record with payment reference
                await self.db_manager.update_ban(ban_info['ban_id'], {
                    'payment_id': payment_result['payment_id'],
                    'appeal_started_at': datetime.now(timezone.utc).isoformat()
                })
                
                logger.info(f"Ban appeal payment created for user {user_id}")
                
                return {
                    'success': True,
                    'payment': {
                        'payment_id': payment_result['payment_id'],
                        'invoice_id': payment_result['invoice_id'],
                        'payment_url': payment_result['payment_url']
                    },
                    'ban_id': ban_info['ban_id']
                }
            else:
                return payment_result
                
        except Exception as e:
            logger.error(f"Error processing ban appeal: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    async def process_successful_payment(self, bot: Bot, payment_id: str) -> Dict[str, Any]:
        """Process successful fine payment and lift ban."""
        try:
            # Get payment info
            payment_info = await self.db_manager.get_payment(payment_id)
            if not payment_info or payment_info['purpose'] != 'fine':
                return {
                    'success': False,
                    'error': 'Invalid payment for ban appeal'
                }
            
            ban_id = payment_info['reference_id']
            ban_info = await self.db_manager.get_ban(ban_id)
            
            if not ban_info or ban_info['status'] != 'active':
                return {
                    'success': False,
                    'error': 'Ban is no longer active'
                }
            
            user_id = ban_info['user_id']
            chat_id = ban_info['chat_id']
            
            # Lift the ban
            unban_result = await self.execute_unban(
                bot, chat_id, user_id, None, 'paid_appeal', ban_id
            )
            
            if unban_result['success']:
                # Send payment confirmation
                await self.notification_service.send_payment_confirmation(
                    bot, user_id, payment_info
                )
                
                logger.info(f"Ban lifted after successful payment: user {user_id}")
                
                return {
                    'success': True,
                    'unban_result': unban_result
                }
            else:
                return unban_result
                
        except Exception as e:
            logger.error(f"Error processing successful payment: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    async def execute_unban(self, bot: Bot, chat_id: int, user_id: int, 
                           admin_id: Optional[int], reason: str = 'manual', 
                           ban_id: Optional[int] = None) -> Dict[str, Any]:
        """Execute complete unban workflow."""
        try:
            # Update ban status
            if ban_id:
                await self.db_manager.update_ban(ban_id, {
                    'status': 'lifted',
                    'lifted_at': datetime.now(timezone.utc).isoformat(),
                    'lifted_by': admin_id,
                    'lift_reason': reason
                })
            else:
                # Find and update active ban
                await self.db_manager.update_ban_status(user_id, chat_id, 'lifted', admin_id)
            
            # Unban user from chat
            unban_success = await self._unban_user_from_chat(bot, chat_id, user_id)
            
            # Create invite link
            invite_link = None
            if unban_success:
                invite_link = await self._create_invite_link(bot, chat_id)
            
            # Send unban notification
            notification_success = await self.notification_service.send_unban_notification(
                bot, user_id, chat_id, invite_link
            )
            
            # Log unban action
            if admin_id:
                await self.db_manager.log_admin_action(
                    chat_id, admin_id, 'unban', {
                        'target_user_id': user_id,
                        'reason': reason,
                        'ban_id': ban_id
                    }
                )
            
            logger.info(f"Unban executed: user {user_id} in chat {chat_id}")
            
            return {
                'success': True,
                'unban_success': unban_success,
                'invite_link': invite_link,
                'notification_success': notification_success
            }
            
        except Exception as e:
            logger.error(f"Error executing unban: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    async def check_expired_bans(self, bot: Bot) -> int:
        """Check and process expired temporary bans."""
        try:
            expired_bans = await self.db_manager.get_expired_bans()
            processed_count = 0
            
            for ban in expired_bans:
                try:
                    unban_result = await self.execute_unban(
                        bot, ban['chat_id'], ban['user_id'], 
                        None, 'expired', ban['ban_id']
                    )
                    
                    if unban_result['success']:
                        processed_count += 1
                        
                except Exception as e:
                    logger.error(f"Error processing expired ban {ban['ban_id']}: {e}")
                    continue
            
            logger.info(f"Processed {processed_count} expired bans")
            return processed_count
            
        except Exception as e:
            logger.error(f"Error checking expired bans: {e}")
            return 0
    
    async def get_ban_statistics(self, chat_id: int) -> Dict[str, Any]:
        """Get ban statistics for a group."""
        try:
            stats = await self.db_manager.get_ban_statistics(chat_id)
            
            return {
                'total_bans': stats.get('total_bans', 0),
                'active_bans': stats.get('active_bans', 0),
                'paid_appeals': stats.get('paid_appeals', 0),
                'expired_bans': stats.get('expired_bans', 0),
                'manual_unbans': stats.get('manual_unbans', 0),
                'top_ban_reasons': stats.get('top_ban_reasons', []),
                'recent_bans': stats.get('recent_bans', [])
            }
            
        except Exception as e:
            logger.error(f"Error getting ban statistics: {e}")
            return {}
    
    async def _kick_user_from_chat(self, bot: Bot, chat_id: int, user_id: int) -> bool:
        """Kick user from chat."""
        try:
            await bot.ban_chat_member(chat_id, user_id)
            logger.info(f"User {user_id} kicked from chat {chat_id}")
            return True
        except Exception as e:
            logger.error(f"Error kicking user {user_id} from chat {chat_id}: {e}")
            return False
    
    async def _unban_user_from_chat(self, bot: Bot, chat_id: int, user_id: int) -> bool:
        """Unban user from chat."""
        try:
            await bot.unban_chat_member(chat_id, user_id)
            logger.info(f"User {user_id} unbanned from chat {chat_id}")
            return True
        except Exception as e:
            logger.error(f"Error unbanning user {user_id} from chat {chat_id}: {e}")
            return False
    
    async def _create_invite_link(self, bot: Bot, chat_id: int) -> Optional[str]:
        """Create temporary invite link."""
        try:
            invite_link = await bot.create_chat_invite_link(
                chat_id,
                member_limit=1,
                expire_date=int((datetime.now(timezone.utc) + timedelta(hours=24)).timestamp())
            )
            return invite_link.invite_link
        except Exception as e:
            logger.error(f"Error creating invite link for chat {chat_id}: {e}")
            return None
