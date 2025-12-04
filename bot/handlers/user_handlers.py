"""
User handlers for the engagement bot.
Handles user commands like points, drops, xid, etc.
"""

import logging
import aiosqlite
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..services.reputation_service import ReputationService
from ..utils.formatters import format_user_stats, format_leaderboard
from ..utils.admin_check import admin_only, is_admin
from ..utils.validators import validate_twitter_handle
from ..utils.messaging import safe_send_dm

logger = logging.getLogger(__name__)


class UserHandlers:
    """Handles all user-related commands and interactions."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.reputation_service = ReputationService(db_manager)

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        message = update.effective_message
        if not message:
            return
        await message.reply_text(text, **kwargs)

    async def handle_start(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /start command - show concise welcome with quick actions."""
        try:
            support_username = None
            try:
                support_username = await self.db_manager.get_support_username()
            except Exception:
                support_username = None

            text = (
                "👋 Welcome!\n\n"
                "Tap the buttons below to get started."
            )

            buttons_row1 = [
                InlineKeyboardButton("📖 Manual", callback_data="show_manual"),
                InlineKeyboardButton("📋 Rules", callback_data="show_rules"),
            ]

            buttons = [buttons_row1]

            if support_username:
                url = f"https://t.me/{support_username.lstrip('@')}"
                buttons.append([InlineKeyboardButton("🆘 Support", url=url)])

            reply_markup = InlineKeyboardMarkup(buttons)

            await self._reply(update, text, reply_markup=reply_markup)
        except Exception as e:
            logger.error(f"Error in handle_start: {e}")
            await self._reply(update, "👋 Welcome! Use /manual for the full guide.")

    async def handle_help(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /help command - show help/manual."""
        try:
            await self.handle_manual(update, context)
        except Exception as e:
            logger.error(f"Error in handle_help: {e}")
            await self._reply(update, "Use /manual to see available commands and help.")

    async def handle_points(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /points command - show user's reputation points."""
        try:
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id

            # Get user stats
            user_stats = await self.reputation_service.get_user_reputation(
                chat_id, user_id
            )
            if user_stats:
                eu = update.effective_user
                if eu and getattr(eu, "username", None):
                    user_stats["username"] = eu.username
                elif eu:
                    first = getattr(eu, "first_name", "") or ""
                    last = getattr(eu, "last_name", "") or ""
                    name = (first + (" " + last if last else "")).strip()
                    if name:
                        user_stats["username"] = name

            if not user_stats:
                await self._reply(
                    update,
                    "📊 **Your Stats**\n\n"
                    "You haven't participated in any sessions yet.\n"
                    "Drop some links and engage to start earning points!",
                    parse_mode="Markdown",
                )
                return

            stats_text = format_user_stats(user_stats)

            # Show leaderboard button only to admins
            try:
                show_leaderboard = await is_admin(user_id, chat_id, context)
            except Exception:
                show_leaderboard = False

            buttons = []
            if show_leaderboard:
                buttons.append(
                    InlineKeyboardButton(
                        "🏆 Leaderboard", callback_data="user_leaderboard"
                    )
                )
            buttons.append(
                InlineKeyboardButton("📈 History", callback_data="user_history")
            )

            keyboard = [
                buttons,
                [InlineKeyboardButton("🔄 Refresh", callback_data="refresh_points")],
                [InlineKeyboardButton("⬅️ Back", callback_data="show_manual")],
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update,
                f"📊 **Your Stats**\n\n{stats_text}",
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in handle_points: {e}")
            await self._reply(update, "❌ Error loading your stats.")

    async def handle_drops(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /drops command - show user's recent drops."""
        try:
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id

            # Get user's recent drops
            drops = await self.db_manager.get_user_drops_scoped(
                chat_id, user_id, limit=10
            )

            if not drops:
                await self._reply(
                    update,
                    "📋 **Your Drops**\n\n"
                    "You haven't dropped any links yet.\n"
                    "Share your X/Twitter links to get started!",
                    parse_mode="Markdown",
                )
                return

            message = "📋 **Your Recent Drops**\n\n"

            for i, drop in enumerate(drops, 1):
                status_emoji = "✅" if int(drop.get("accepted") or 0) == 1 else "⏳"
                handle = drop.get("x_username") or "Unknown"
                ts = str(drop.get("timestamp") or "")
                date_str = ts[:10] if ts else ""
                message += f"{i}. {status_emoji} **{handle}**\n"
                message += f"   🔗 [Link]({drop.get('link')})\n"
                if date_str:
                    message += f"   📅 {date_str}\n"
                message += f"   ⚡ Reactions: {int(drop.get('reaction_count') or 0)}\n"

                message += "\n"

            keyboard = [
                [
                    InlineKeyboardButton("📊 Stats", callback_data="user_stats"),
                    InlineKeyboardButton("🔄 Refresh", callback_data="refresh_drops"),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update, message, reply_markup=reply_markup, parse_mode="Markdown"
            )

        except Exception as e:
            logger.error(f"Error in handle_drops: {e}")
            await self._reply(update, "❌ Error loading your drops.")

    async def handle_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if getattr(update.effective_chat, "type", None) != "private":
                await self._reply(update, "❌ Run /balance in bot DM.")
                return
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id
            try:
                if await is_admin(user_id, chat_id, context):
                    return
            except Exception:
                pass
            bal = await self.db_manager.get_user_balance(user_id)
            text = (
                f"👛 <b>Your Balance</b>\n\n"
                f"Balance: <b>${bal:.2f}</b> USD\n\n"
                "Use balance for drop or fine if sufficient."
            )
            keyboard = [
                [InlineKeyboardButton("➕ Add Funds", callback_data="pay:gateway:addfunds:heleket")],
                [InlineKeyboardButton("📄 Pending Payments", callback_data="pay:pending")],
                [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:addfunds")],
                [InlineKeyboardButton("⚡ Use Balance for Drop", callback_data="pay:charge:drop")],
                [InlineKeyboardButton("🚫 Use Balance for Fine", callback_data="pay:charge:fine")],
            ]
            await self._reply(update, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as e:
            logger.error(f"Error in handle_balance: {e}")
            await self._reply(update, "❌ Error loading balance.")

    async def handle_changexid(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /changexid command - request change of Twitter handle for admin approval."""
        try:
            if not context.args:
                await self._reply(update, "Usage: /changexid @newxid")
                return
            user = update.effective_user
            new_xid = context.args[0].lstrip("@")
            if not validate_twitter_handle(new_xid):
                await self._reply(update, "❌ Invalid Twitter handle format.")
                return
            await self.db_manager.set_pending_xid(user.id, user.username or "", new_xid)
            await self._reply(
                update,
                f"✅ Your change request to '@{new_xid}' has been recorded and awaits admin approval.\nYour TG ID: {user.id}",
            )
            try:
                await safe_send_dm(
                    context.bot, user.id, "Your XID change request is pending approval."
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error in handle_xid: {e}")
            await self._reply(update, "❌ Error recording XID change.")

    async def handle_myxid(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            user_id = update.effective_user.id
            try:
                await self.db_manager.ensure_xid_pending_column()
            except Exception:
                pass
            async with aiosqlite.connect(self.db_manager.db_path) as db:
                async with db.execute(
                    "SELECT x_username, pending_x FROM xid_map WHERE tg_id = ?",
                    (user_id,),
                ) as cursor:
                    row = await cursor.fetchone()
            if not row:
                await self._reply(
                    update,
                    "No XID set. Drop a link to auto-save, or use /changexid @handle.",
                )
                return
            cur = row[0] or "-"
            pen = row[1] or ""
            msg = f"Current XID: {cur}"
            if pen:
                msg += f"\nPending: {pen}"
            await self._reply(update, msg)
        except Exception as e:
            logger.error(f"Error in handle_myxid: {e}")
            await self._reply(update, "❌ Error loading XID.")

    async def handle_leaderboard(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /leaderboard command - show top users."""
        try:
            # Only admins may run the full leaderboard command
            if not await admin_only(update, context):
                return
            chat_id = update.effective_chat.id
            topic_id = getattr(update.effective_message, "message_thread_id", None)

            # Get leaderboard data
            if topic_id:
                leaderboard = await self.reputation_service.get_topic_leaderboard(
                    chat_id, topic_id
                )
                title = f"🏆 **Topic #{topic_id} Leaderboard**"
            else:
                leaderboard = await self.reputation_service.get_group_leaderboard(
                    chat_id
                )
                title = "🏆 **Group Leaderboard**"

            if not leaderboard:
                await self._reply(
                    update,
                    f"{title}\n\n"
                    "No data available yet.\n"
                    "Start engaging to see the leaderboard!",
                    parse_mode="Markdown",
                )
                return

            leaderboard_text = format_leaderboard(leaderboard)

            keyboard = [
                [
                    InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                    InlineKeyboardButton(
                        "🔄 Refresh", callback_data="user_leaderboard"
                    ),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update,
                f"{title}\n\n{leaderboard_text}",
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in handle_leaderboard: {e}")
            await self._reply(update, "❌ Error loading leaderboard.")

    async def handle_manual(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /manual command - show user manual."""
        try:
            chat_id = update.effective_chat.id
            group_info = await self.db_manager.get_group(chat_id)
            group_mode = group_info.get("mode", "session") if group_info else "session"

            manual_text = f"""
📖 **User Manual**

**Current Mode:** {group_mode.title()}

**Basic Commands:**
• /points — View your reputation points
• /drops — See your recent drops
• /myxid — View your current/pending X handle
• /changexid @handle — Request to change your X/Twitter handle
• /rules — Engagement rules

**How to Engage:**
"""

            if str(group_mode) == "session":
                manual_text += """
**Session Mode (Default):**
1. Wait for admin to start a session
2. Drop your X/Twitter link when session is active
3. Drops are blocked during signout periods
4. Each group sets a limit on drops per session (`/setmaxdrops`)
5. Duplicate drops (same tweet/status) and links with tracking parameters are removed
6. If your registered XID differs from the link’s handle, your drop is removed — use `/xid` or `/changexid`
7. Engage with others’ content (like, retweet, comment)
8. Sign out in the designated signout topic when done

**Session Tips:**
• Drop only when a session is active
• Admin drops are ignored and not recorded
• Use clean links without tracking parameters
"""

            elif isinstance(group_mode, str) and (
                group_mode.startswith("links") or ":" in str(group_mode)
            ):
                try:
                    parts = str(group_mode).split(":")
                    reactions_needed = int(parts[1]) if len(parts) > 1 else 20
                except Exception:
                    reactions_needed = 20
                manual_text += f"""
**Links Mode ({reactions_needed} reactions):**
1. Gather {reactions_needed} reactions before dropping
2. Bot deletes your original link and resends a structured post after validation
3. Reaction requirements can be changed by admins per topic/group

**Engagement Rules:**
• React genuinely — no spam reactions
• Quality over quantity — meaningful interactions count more
"""

            elif group_mode == "paid":
                manual_text += """
**Paid Mode:**
1. Purchase a drop slot using `/buydrop`
2. Choose payment method (Cryptomus or Heleket)
3. Complete payment to unlock drop permission
4. Drop your link once payment is confirmed
5. Each payment allows one drop per session

**Payment Commands:**
• /buydrop - Purchase drop permission
• /pendingpayments - Check payment status
"""

            manual_text += """

**Payments & Bans:**
• If banned, use /payfine to unban
• If muted, use /payunmute to restore messaging
• Use payment buttons in DM to complete transactions
• Automatic unban/unmute after payment

**Anti-Scam & XID:**
• Drops are deleted if the link’s X ID maps to another Telegram account
• Conflicting usernames/XIDs reduce reputation
• Use /changexid @handle to request changes (admin approval required)

**Tips for Success:**
• Set your Twitter handle with /xid @yourhandle
• Engage genuinely with others' content
• Follow group rules and be respectful
• Check leaderboard to track your progress

Need help? Use /support to contact support.
            """

            # Add Support button if configured
            support_username = await self.db_manager.get_support_username()
            support_button_row = []
            if support_username:
                url = f"https://t.me/{support_username.lstrip('@')}"
                support_button_row = [InlineKeyboardButton("🆘 Support", url=url)]

            keyboard = [
                [
                    InlineKeyboardButton("📋 Rules", callback_data="show_rules"),
                    InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                ]
                + (support_button_row if support_button_row else [])
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update, manual_text, reply_markup=reply_markup, parse_mode="Markdown"
            )

        except Exception as e:
            logger.error(f"Error in handle_manual: {e}")
            await self._reply(update, "❌ Error loading manual.")

    async def handle_commands(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /commands - list all user commands and descriptions."""
        try:
            commands_text = (
                "📜 **Available User Commands**\n\n"
                "• /start — Welcome and quick manual\n"
                "• /help — Same as manual\n"
                "• /manual — Detailed usage guide\n"
                "• /rules — Engagement rules\n"
                "• /points — View your reputation points\n"
                "• /drops — View your recent drops\n"
                "• /xid @handle — Request XID change (await admin approval)\n"
                "• /changexid @handle — Alias to request XID change\n"
                "• /myxid — View current and pending XID\n"
                "• /leaderboard — View top users\n"
                "• /support — Contact support\n"
                "• /commands — Show this list\n\n"
                "**Session Mode Tips**\n"
                "• Drop only when a session is active\n"
                "• Drops are blocked during signout\n"
                "• Multiple or duplicate drops are removed\n"
                "• Clean links only — no tracking parameters\n"
            )
            keyboard = [
                [
                    InlineKeyboardButton("📖 Manual", callback_data="show_manual"),
                    InlineKeyboardButton("📋 Rules", callback_data="show_rules"),
                    InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                ]
            ]
            await self._reply(
                update,
                commands_text,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Error in handle_commands: {e}")
            await self._reply(update, "❌ Error loading commands list.")

    async def handle_support(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /support command - show button to message support."""
        try:
            support_username = await self.db_manager.get_support_username()
            if not support_username:
                await self._reply(
                    update,
                    "⚠️ Support is not configured yet. Please contact group admins.",
                )
                return
            url = f"https://t.me/{support_username.lstrip('@')}"
            keyboard = [[InlineKeyboardButton("🆘 Message Support", url=url)]]
            await self._reply(
                update,
                "If you need help, tap the button to message support.",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
        except Exception as e:
            logger.error(f"Error in handle_support: {e}")
            await self._reply(update, "❌ Error showing support options.")

    async def handle_getgroupid(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /getgroupid - reply with group title and chat id."""
        try:
            # Only admins may run this command
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            title = getattr(chat, "title", None) or "Private Chat"
            await self._reply(update, f"Group: {title}\nID: {chat.id}")
        except Exception as e:
            logger.error(f"Error in handle_getgroupid: {e}")
            await self._reply(update, "❌ Error fetching group id.")

    async def handle_rules(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /rules command - show engagement rules."""
        try:
            rules_text = """
📋 **Engagement Rules**

**General Rules:**
1. **Genuine Engagement Only** — real likes, retweets, and comments
2. **No Spam** — quality interactions over quantity
3. **Respect Others** — be courteous and professional
4. **One Account** — use your main X/Twitter account
5. **Follow Admins** — obey admin instructions and bot messages

**Session Mode (Default):**
• Drops are allowed only when a session is active
• Drops are blocked during signout periods
• Admin drops are ignored and not recorded
• Each group sets a limit on drops per session (`/setmaxdrops`)
• Duplicate drops (same tweet/status) are removed
• Links with tracking parameters are removed
• If your registered XID differs from the link’s handle, your drop is removed; use `/xid` or `/changexid`

**Links Mode (Topics/Groups):**
• You must gather the required reactions before dropping
• Reaction requirement is set per topic/group (e.g., `links:20`)
• Bot deletes your original link and resends a structured post after validation

**Paid Mode:**
• Purchase a drop slot using `/buydrop`
• Drop permission is consumed on use
• Use `/checkpayment` and `/pendingpayments` to monitor status

**XID Mapping & Anti-Scam:**
• Drops are deleted if the link’s X ID is mapped to another Telegram account
• Dropping links for banned/muted owners is not allowed
• Use `/changexid @your_handle` to request changes (admin approval required)
• You’ll receive a DM when the request is processed

**Reputation System:**
• Earn points for quality engagement and proper signout
• Lose points for violations (duplicate/multiple drops, conflicts, fake done)
• Check `/points` for your standing

**Getting Help:**
• Use `/manual` for detailed instructions
• Contact group admins for support
• Report issues to administrators
            """

            keyboard = [
                [
                    InlineKeyboardButton("📖 Manual", callback_data="show_manual"),
                    InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update, rules_text, reply_markup=reply_markup, parse_mode="Markdown"
            )

        except Exception as e:
            logger.error(f"Error in handle_rules: {e}")
            await self._reply(update, "❌ Error loading rules.")
