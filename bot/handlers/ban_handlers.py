"""
Ban handlers for the engagement bot.
Handles ban management and payment workflows.
"""

import logging
from typing import Dict, Optional
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..payments.payment_service import PaymentService
from ..services.notification_service import NotificationService
from ..utils.formatters import format_ban_message

logger = logging.getLogger(__name__)


class BanHandlers:
    """Handles all ban-related operations and payment workflows."""

    def __init__(self, db_manager: DatabaseManager, db_file: str):
        self.db_manager = db_manager
        self.payment_service = PaymentService(db_manager, db_file)
        self.notification_service = NotificationService(db_manager)

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        message = update.effective_message
        if not message:
            return
        await message.reply_text(text, **kwargs)

    async def ban_user(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /ban command."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "Usage: `/ban @username [reason] [days]`\n\n"
                    "Examples:\n"
                    "• `/ban @user spam` - Permanent ban for spam (requires payment to unban)\n"
                    "• `/ban @user fake_engagement 7` - 7-day temporary ban\n"
                    "• `/ban @user` - Permanent ban (no reason)",
                    parse_mode="Markdown",
                )
                return

            # Parse arguments
            username = context.args[0].replace("@", "")
            reason = context.args[1] if len(context.args) > 1 else "violation"
            duration_days = None

            if len(context.args) > 2:
                # Accept either an integer number of days, or a value like '7d'
                raw = str(context.args[2]).strip().lower()
                try:
                    if raw.endswith("d"):
                        days = int(raw[:-1])
                    else:
                        days = int(raw)

                    # Validate days range 1-366
                    if not (1 <= days <= 366):
                        raise ValueError("Invalid duration")

                    duration_days = days
                except Exception:
                    await self._reply(
                        update,
                        "❌ Invalid duration. Use days (1-366), e.g. `7` or `7d`.",
                    )
                    return

            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id

            # Find user by username
            try:
                # This is a simplified approach - in practice, you'd need to track users
                user_data = await self.db_manager.find_user_by_username(
                    chat_id, username
                )
                if not user_data:
                    await self._reply(
                        update, f"❌ User @{username} not found in database."
                    )
                    return

                user_id = user_data["user_id"]

            except Exception:
                await self._reply(update, f"❌ Could not find user @{username}.")
                return

            # Execute ban
            success = await self._execute_ban(
                chat_id, user_id, admin_id, reason, duration_days, context
            )

            if success:
                duration_text = (
                    f" for {duration_days} days" if duration_days else " permanently"
                )
                await self._reply(
                    update,
                    f"✅ User @{username} has been banned{duration_text}.\n"
                    f"Reason: {reason}",
                    parse_mode="Markdown",
                )
            else:
                await self._reply(update, "❌ Failed to ban user.")

        except Exception as e:
            logger.error(f"Error in ban_user: {e}")
            await self._reply(update, "❌ Error processing ban command.")

    async def unban_user(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /unban command."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            if len(context.args) < 1:
                await self._reply(
                    update, "Usage: `/unban @username`", parse_mode="Markdown"
                )
                return

            username = context.args[0].replace("@", "")
            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id

            # Find user
            user_data = await self.db_manager.find_user_by_username(chat_id, username)
            if not user_data:
                await self._reply(update, f"❌ User @{username} not found.")
                return

            user_id = user_data["user_id"]

            # Execute unban
            success = await self._execute_unban(chat_id, user_id, admin_id, context)

            if success:
                await self._reply(update, f"✅ User @{username} has been unbanned.")
            else:
                await self._reply(
                    update, "❌ Failed to unban user or user was not banned."
                )

        except Exception as e:
            logger.error(f"Error in unban_user: {e}")
            await self._reply(update, "❌ Error processing unban command.")

    async def handle_ban_appeal(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle ban appeal and payment workflow."""
        try:
            user_id = update.effective_user.id

            # Check if user is banned
            ban_info = await self.db_manager.get_active_ban(user_id)
            if not ban_info:
                await self._reply(update, "❌ You are not currently banned.")
                return

            chat_id = ban_info["chat_id"]
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get("fine_amount", 5.00) if group_info else 5.00

            # Show payment options
            keyboard = [
                [
                    InlineKeyboardButton(
                        "💳 Pay with Cryptomus",
                        callback_data=f"pay_fine_cryptomus_{ban_info['ban_id']}",
                    ),
                    InlineKeyboardButton(
                        "💰 Pay with Heleket",
                        callback_data=f"pay_fine_heleket_{ban_info['ban_id']}",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "📄 View Ban Details",
                        callback_data=f"ban_details_{ban_info['ban_id']}",
                    ),
                    InlineKeyboardButton(
                        "📊 Payment Status",
                        callback_data=f"payment_status_{ban_info['ban_id']}",
                    ),
                ],
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            ban_message = format_ban_message(ban_info, fine_amount)

            await self._reply(
                update, ban_message, reply_markup=reply_markup, parse_mode="Markdown"
            )

        except Exception as e:
            logger.error(f"Error in handle_ban_appeal: {e}")
            await self._reply(update, "❌ Error processing ban appeal.")

    async def process_fine_payment(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        ban_id: int,
        gateway: str,
    ) -> None:
        """Process fine payment for ban appeal."""
        try:
            user_id = update.effective_user.id

            # Get ban info
            ban_info = await self.db_manager.get_ban(ban_id)
            if not ban_info or ban_info["user_id"] != user_id:
                await update.callback_query.answer("❌ Invalid ban record.")
                return

            if ban_info["status"] != "active":
                await update.callback_query.answer("❌ Ban is no longer active.")
                return

            chat_id = ban_info["chat_id"]
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get("fine_amount", 5.00) if group_info else 5.00

            # Create payment
            payment_result = await self.payment_service.create_payment(
                user_id=user_id,
                amount=fine_amount,
                gateway=gateway,
                purpose="fine",
                chat_id=chat_id,
            )

            if payment_result.get("success"):
                payment_info = {
                    "payment_url": payment_result["payment_url"],
                    "payment_id": payment_result["payment_id"],
                }

                keyboard = [
                    [
                        InlineKeyboardButton(
                            "💳 Pay Now", url=payment_info["payment_url"]
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "🔄 Check Status",
                            callback_data=f"check_payment_{payment_info['payment_id']}",
                        ),
                        InlineKeyboardButton(
                            "❌ Cancel", callback_data="cancel_payment"
                        ),
                    ],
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
                    message, reply_markup=reply_markup, parse_mode="Markdown"
                )

                # Set up payment monitoring
                context.job_queue.run_once(
                    self._check_payment_status,
                    when=30,  # Check after 30 seconds
                    data={
                        "payment_id": payment_info["payment_id"],
                        "user_id": user_id,
                        "ban_id": ban_id,
                    },
                )

            else:
                await update.callback_query.answer(f"❌ {payment_result['error']}")

        except Exception as e:
            logger.error(f"Error in process_fine_payment: {e}")
            await update.callback_query.answer("❌ Error creating payment.")

    async def _execute_ban(
        self,
        chat_id: int,
        user_id: int,
        admin_id: int,
        reason: str,
        duration_days: Optional[int],
        context: ContextTypes.DEFAULT_TYPE,
    ) -> bool:
        """Execute the ban process."""
        try:
            # Calculate expiry if temporary ban
            expires_at = None
            if duration_days:
                expires_at = datetime.now() + timedelta(days=duration_days)
            # Create ban record
            ban_data = {
                "chat_id": chat_id,
                "user_id": user_id,
                "admin_id": admin_id,
                "reason": reason,
                "expires_at": expires_at.isoformat() if expires_at else None,
                "status": "active",
            }

            ban_id = await self.db_manager.add_ban(**ban_data)

            # Kick user from chat
            try:
                await context.bot.ban_chat_member(chat_id, user_id)

                # If temporary ban, schedule unban
                if duration_days:
                    context.job_queue.run_once(
                        self._auto_unban,
                        when=duration_days * 24 * 3600,
                        data={"chat_id": chat_id, "user_id": user_id, "ban_id": ban_id},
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

    async def _execute_unban(
        self,
        chat_id: int,
        user_id: int,
        admin_id: int,
        context: ContextTypes.DEFAULT_TYPE,
    ) -> bool:
        """Execute the unban process."""
        try:
            # Update ban record
            success = await self.db_manager.update_ban_status(
                user_id, chat_id, "lifted", admin_id
            )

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

    async def _send_ban_notification(
        self, user_id: int, ban_data: Dict, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Send ban notification to user via DM."""
        try:
            chat_id = ban_data["chat_id"]
            group_info = await self.db_manager.get_group(chat_id)
            fine_amount = group_info.get("fine_amount", 5.00) if group_info else 5.00

            keyboard = [
                [
                    InlineKeyboardButton(
                        "💰 Pay Fine to Appeal", callback_data="appeal_ban"
                    )
                ]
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
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error sending ban notification: {e}")

    async def _send_unban_notification(
        self, user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Send unban notification to user via DM."""
        try:
            # Get group invite link
            try:
                invite_link = await context.bot.create_chat_invite_link(
                    chat_id,
                    member_limit=1,
                    expire_date=int((datetime.now() + timedelta(hours=24)).timestamp()),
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
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error sending unban notification: {e}")

    async def _check_payment_status(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Check payment status and process unban if paid."""
        try:
            job_data = context.job.data
            payment_id = job_data["payment_id"]
            user_id = job_data["user_id"]
            ban_id = job_data["ban_id"]

            # Check payment status
            status_info = await self.payment_service.check_payment_status(
                str(payment_id)
            )

            if status_info.get("status") == "completed":
                # Process automatic unban
                ban_info = await self.db_manager.get_ban(ban_id)
                if ban_info and ban_info["status"] == "active":
                    await self._execute_unban(
                        ban_info["chat_id"], user_id, None, context  # System unban
                    )

                    # Update ban record with payment info
                    await self.db_manager.update_ban(
                        ban_id, {"status": "paid_appeal", "payment_id": payment_id}
                    )

        except Exception as e:
            logger.error(f"Error checking payment status: {e}")

    async def _auto_unban(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Automatically unban user after temporary ban expires."""
        try:
            job_data = context.job.data
            chat_id = job_data["chat_id"]
            user_id = job_data["user_id"]
            ban_id = job_data["ban_id"]

            # Execute unban
            await self._execute_unban(chat_id, user_id, None, context)

            # Update ban record
            await self.db_manager.update_ban(ban_id, {"status": "expired"})

        except Exception as e:
            logger.error(f"Error in auto unban: {e}")

    async def mute_user(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /mute command. Temporarily restrict a user from sending messages for N days."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            if len(context.args) < 2:
                await self._reply(update, "Usage: `/mute @username [days]`")
                return

            username = context.args[0].replace("@", "")
            raw = str(context.args[1]).strip().lower()
            try:
                if raw.endswith("d"):
                    days = int(raw[:-1])
                else:
                    days = int(raw)
                if not (1 <= days <= 365):
                    raise ValueError()
            except Exception:
                await self._reply(
                    update, "❌ Invalid duration. Use days (1-365), e.g. `7` or `7d`."
                )
                return

            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id

            user_data = await self.db_manager.find_user_by_username(chat_id, username)
            if not user_data:
                await self._reply(update, f"❌ User @{username} not found in database.")
                return

            user_id = user_data["user_id"]

            success = await self._execute_mute(
                chat_id, user_id, admin_id, days, context
            )

            if success:
                await self._reply(update, f"✅ User @{username} muted for {days} days.")
            else:
                await self._reply(update, "❌ Failed to mute user.")

        except Exception as e:
            logger.error(f"Error in mute_user: {e}")
            await self._reply(update, "❌ Error processing mute command.")

    async def warndefaulters_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Admin command: add a warning for each defaulter from last concluded session."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            chat_id = update.effective_chat.id
            session_obj = await self.db_manager.get_last_concluded_session_obj(chat_id)
            if not session_obj:
                await self._reply(
                    update, "⚠️ No concluded session to identify defaulters."
                )
                return

            session_id = session_obj.id
            droppers = await self.db_manager.get_all_droppers(session_id, chat_id)
            done = await self.db_manager.get_session_signouts(session_id, chat_id)
            done_ids = {
                row["tg_id"] if isinstance(row, dict) else row[0] for row in done
            }
            defaulters = set(droppers) - done_ids

            if not defaulters:
                await self._reply(
                    update, "✅ No defaulters found in the last concluded session."
                )
                return

            warned = 0
            for tg_id in defaulters:
                try:
                    await self.db_manager.add_warning(chat_id, tg_id, "defaulter")
                    warned += 1
                    # try DM
                    try:
                        await context.bot.send_message(
                            chat_id=tg_id,
                            text="⚠️ You have been warned for not completing the session signout. Continued violations may lead to restrictions or bans.",
                        )
                    except Exception:
                        pass
                except Exception:
                    continue

            await self._reply(update, f"✅ Warned {warned} defaulter(s).")
        except Exception as e:
            logger.error(f"Error in warndefaulters_cmd: {e}")
            await self._reply(update, "❌ Error processing warndefaulters command.")

    async def unmute_user(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /unmute command to lift restrictions immediately."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            if len(context.args) < 1:
                await self._reply(update, "Usage: `/unmute @username`")
                return

            username = context.args[0].replace("@", "")
            chat_id = update.effective_chat.id
            admin_id = update.effective_user.id

            user_data = await self.db_manager.find_user_by_username(chat_id, username)
            if not user_data:
                await self._reply(update, f"❌ User @{username} not found.")
                return

            user_id = user_data["user_id"]

            success = await self._execute_unmute(chat_id, user_id, admin_id, context)

            if success:
                await self._reply(update, f"✅ User @{username} has been unmuted.")
            else:
                await self._reply(update, "❌ Failed to unmute user.")

        except Exception as e:
            logger.error(f"Error in unmute_user: {e}")
            await self._reply(update, "❌ Error processing unmute command.")

    async def _execute_mute(
        self,
        chat_id: int,
        user_id: int,
        admin_id: int,
        duration_days: int,
        context: ContextTypes.DEFAULT_TYPE,
    ) -> bool:
        """Apply mute (restrict sending messages) for the specified number of days."""
        try:
            until_ts = int((datetime.now() + timedelta(days=duration_days)).timestamp())

            perms = ChatPermissions(
                can_send_messages=False,
                can_send_media_messages=False,
                can_send_other_messages=False,
                can_add_web_page_previews=False,
            )

            try:
                await context.bot.restrict_chat_member(
                    chat_id, user_id, permissions=perms, until_date=until_ts
                )

                # Optionally schedule an unmute job to ensure cleanup/notifications
                context.job_queue.run_once(
                    self._auto_unmute,
                    when=duration_days * 24 * 3600,
                    data={"chat_id": chat_id, "user_id": user_id},
                )
            except Exception as e:
                logger.error(f"Error muting user: {e}")
                return False

            return True

        except Exception as e:
            logger.error(f"Error in _execute_mute: {e}")
            return False

    async def _execute_unmute(
        self,
        chat_id: int,
        user_id: int,
        admin_id: Optional[int],
        context: ContextTypes.DEFAULT_TYPE,
    ) -> bool:
        """Lift mute restrictions for a user."""
        try:
            perms = ChatPermissions(
                can_send_messages=True,
                can_send_media_messages=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True,
            )
            try:
                await context.bot.restrict_chat_member(
                    chat_id, user_id, permissions=perms
                )
            except Exception as e:
                logger.error(f"Error unmuting user: {e}")
                return False

            return True

        except Exception as e:
            logger.error(f"Error in _execute_unmute: {e}")
            return False

    async def _auto_unmute(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Automatically unmute user after temporary mute expires."""
        try:
            job_data = context.job.data
            chat_id = job_data["chat_id"]
            user_id = job_data["user_id"]

            await self._execute_unmute(chat_id, user_id, None, context)

        except Exception as e:
            logger.error(f"Error in auto unmute: {e}")

    async def _is_admin(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> bool:
        """Check if user is admin."""
        try:
            chat_member = await context.bot.get_chat_member(
                update.effective_chat.id, update.effective_user.id
            )
            return chat_member.status in ["administrator", "creator"]
        except Exception:
            return False

    async def mutedefaulters_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Admin command: restrict defaulters (mute) for N days based on last concluded session."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            if not context.args:
                await self._reply(
                    update, "Usage: /mutedefaulters <days> (e.g., 7 or 7d)"
                )
                return

            raw = str(context.args[0]).strip().lower()
            try:
                if raw.endswith("d"):
                    days = int(raw[:-1])
                else:
                    days = int(raw)
                if days <= 0 or days > 365:
                    raise ValueError()
            except Exception:
                await self._reply(
                    update, "❌ Invalid duration. Use days (1-365), e.g. `7` or `7d`."
                )
                return

            chat = update.effective_chat
            chat_id = chat.id

            # Get last concluded session
            session_obj = await self.db_manager.get_last_concluded_session_obj(chat_id)
            if not session_obj:
                await self._reply(
                    update, "⚠️ No concluded session to identify defaulters."
                )
                return

            session_id = session_obj.id

            droppers = await self.db_manager.get_all_droppers(session_id, chat_id)
            done = await self.db_manager.get_session_signouts(session_id, chat_id)
            done_ids = {
                row["tg_id"] if isinstance(row, dict) else row[0] for row in done
            }
            droppers_ids = set(droppers)
            defaulters = droppers_ids - done_ids

            if not defaulters:
                await self._reply(
                    update, "✅ No defaulters found in the last concluded session."
                )
                return

            restricted_count = 0
            failed_count = 0

            for tg_id in defaulters:
                # Skip admins
                try:
                    from ..utils.admin_check import is_admin

                    if await is_admin(tg_id, chat_id, context):
                        continue
                except Exception:
                    pass

                try:
                    member = await context.bot.get_chat_member(chat_id, tg_id)
                    if member.status in ("left", "kicked"):
                        continue

                    ok = await self._execute_mute(
                        chat_id, tg_id, update.effective_user.id, days, context
                    )
                    if ok:
                        restricted_count += 1
                        # safe DM
                        try:
                            await context.bot.send_message(
                                chat_id=tg_id,
                                text=f"🚫 You have been restricted in the group *{chat.title}* for {days} day(s) for being a defaulter.",
                                parse_mode="Markdown",
                            )
                        except Exception:
                            pass
                    else:
                        failed_count += 1

                except Exception:
                    # user not found or other issue
                    failed_count += 1

            msg = f"✅ Restricted {restricted_count} defaulter(s) for {days} day(s)."
            if failed_count:
                msg += f" ⚠️ Failed to restrict {failed_count} (likely left or bot lacks permission)."

            await self._reply(update, msg)

        except Exception as e:
            logger.error(f"Error in mutedefaulters_cmd: {e}")
            await self._reply(update, "❌ Error processing mutedefaulters command.")

    async def bandefaulters_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Admin command: ban/kick defaulters permanently (or use days for temp bans)."""
        try:
            if not await self._is_admin(update, context):
                await self._reply(update, "❌ Admin access required.")
                return

            # Optional days arg: if provided and integer, perform temp ban for N days
            duration_days = None
            if context.args:
                raw = str(context.args[0]).strip().lower()
                try:
                    if raw.endswith("d"):
                        days = int(raw[:-1])
                    else:
                        days = int(raw)
                    if 1 <= days <= 365:
                        duration_days = days
                    else:
                        await self._reply(
                            update,
                            "❌ Invalid duration. Use days (1-365) or omit for permanent ban.",
                        )
                        return
                except Exception:
                    await self._reply(
                        update,
                        "❌ Invalid duration format. Use days (1-365), e.g. `7` or `7d`, or omit for permanent ban.",
                    )
                    return
            chat = update.effective_chat
            chat_id = chat.id

            session_obj = await self.db_manager.get_last_concluded_session_obj(chat_id)
            if not session_obj:
                await self._reply(
                    update, "⚠️ No concluded session to identify defaulters."
                )
                return

            session_id = session_obj.id

            droppers = await self.db_manager.get_all_droppers(session_id, chat_id)
            done = await self.db_manager.get_session_signouts(session_id, chat_id)
            done_ids = {
                row["tg_id"] if isinstance(row, dict) else row[0] for row in done
            }
            droppers_ids = set(droppers)
            defaulters = droppers_ids - done_ids

            if not defaulters:
                await self._reply(
                    update, "✅ No defaulters found in the last concluded session."
                )
                return

            kicked_count = 0
            failed_count = 0

            for tg_id in defaulters:
                try:
                    member = await context.bot.get_chat_member(chat_id, tg_id)
                    if member.status in ("administrator", "creator"):
                        continue

                    success = await self._execute_ban(
                        chat_id,
                        tg_id,
                        update.effective_user.id,
                        "defaulter",
                        duration_days,
                        context,
                    )
                    if success:
                        kicked_count += 1
                        try:
                            await context.bot.send_message(
                                chat_id=tg_id,
                                text=f"🚫 You've been removed from {chat.title} for being a defaulter. Contact an admin if this was a mistake.",
                            )
                        except Exception:
                            pass
                    else:
                        failed_count += 1

                except Exception:
                    failed_count += 1

            msg = f"✅ Kicked {kicked_count} defaulter(s)."
            if failed_count:
                msg += f" ⚠️ Failed to kick {failed_count} (possibly already left or insufficient bot rights)."

            await self._reply(update, msg)

        except Exception as e:
            logger.error(f"Error in bandefaulters_cmd: {e}")
            await self._reply(update, "❌ Error processing bandefaulters command.")
