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

    async def handle_custombot(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            chat = update.effective_chat
            if getattr(chat, "type", None) != "private":
                await self._reply(update, "❌ Run this command in bot DM.")
                return
            context.user_data.pop("custombot_name", None)
            context.user_data.pop("custombot_admins", None)
            context.user_data.pop("custombot_request_id", None)
            context.user_data["awaiting_custombot_name"] = True
            await self._reply(update, "🛠️ Enter desired bot name:")
        except Exception as e:
            logger.error(f"Error in handle_custombot: {e}")
            await self._reply(update, "❌ Error starting custom bot request.")

    async def handle_user_text_input(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        message = update.effective_message
        if not message or not getattr(message, "text", None):
            return
        chat = update.effective_chat
        if getattr(chat, "type", None) != "private":
            return
        text = (message.text or "").strip()
        if context.user_data.get("awaiting_custombot_name"):
            context.user_data.pop("awaiting_custombot_name", None)
            context.user_data["custombot_name"] = text[:64]
            context.user_data["awaiting_custombot_admins"] = True
            await self._reply(update, "👥 Enter Superadmin Usernames (comma-separated):")
            return
        if context.user_data.get("awaiting_custombot_admins"):
            context.user_data.pop("awaiting_custombot_admins", None)
            admins_text = text
            context.user_data["custombot_admins"] = admins_text[:256]
            try:
                user_id = update.effective_user.id
                name = context.user_data.get("custombot_name") or "CustomBot"
                admins = context.user_data.get("custombot_admins") or ""
                from ..utils.validators import validate_telegram_username
                raw_items = [a.strip() for a in admins.split(",") if a.strip()]
                usernames = []
                for itm in raw_items:
                    uname = itm.lstrip("@")
                    if validate_telegram_username(uname):
                        usernames.append(uname)
                resolved_ids = []
                for uname in usernames:
                    try:
                        rec = await self.db_manager.get_user_by_username(uname)
                        if rec and rec.get("tg_id"):
                            resolved_ids.append(str(int(rec.get("tg_id"))))
                    except Exception:
                        pass
                fee = getattr(__import__('config'), 'CUSTOM_BOT_FEE_USD', 20.0)
                rid = await self.db_manager.create_custom_bot_request(
                    int(user_id),
                    name,
                    ",".join(resolved_ids),
                    float(fee),
                    superadmin_usernames=",".join(usernames),
                    superadmin_ids_resolved=",".join(resolved_ids),
                )
                context.user_data["custombot_request_id"] = rid
            except Exception:
                pass
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    f"💳 Pay ${getattr(__import__('config'), 'CUSTOM_BOT_FEE_USD', 20.0):.2f}",
                    callback_data="pay:gateway:custombot:heleket"
                )],
                [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
            ])
            await self._reply(
                update,
                "💼 Custom Bot Request\n\n"
                "• Single-group bot\n"
                f"• Fee: ${getattr(__import__('config'), 'CUSTOM_BOT_FEE_USD', 20.0):.2f} (configurable)\n"
                "• 7-day free trial; subscription per group after\n\n"
                "Tap Pay to submit your request.",
                reply_markup=kb,
            )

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
            bal = await self.db_manager.get_user_balance(user_id)
            text = (
                f"👛 <b>Your Balance</b>\n\n"
                f"Balance: <b>${bal:.2f}</b> USD\n\n"
                "Use balance for drop or fine if sufficient."
            )
            keyboard = [
                [
                    InlineKeyboardButton("➕ Add Funds", callback_data="pay:add_funds"),
                    InlineKeyboardButton("📄 Pending", callback_data="pay:pending"),
                ],
                [
                    InlineKeyboardButton("👥 Group Balance", callback_data="ub:group_balance"),
                    InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:addfunds"),
                ],
                [
                    InlineKeyboardButton("⚡ Use Drop", callback_data="pay:charge:drop"),
                    InlineKeyboardButton("🚫 Use Fine", callback_data="pay:charge:fine"),
                ],
            ]
            await self._reply(update, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as e:
            logger.error(f"Error in handle_balance: {e}")
            await self._reply(update, "❌ Error loading balance.")

    async def handle_changexid(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /changexid: auto-approve if no conflict; else queue for admin."""
        try:
            if not context.args:
                await self._reply(update, "Usage: /changexid @newxid")
                return
            user = update.effective_user
            chat_id = update.effective_chat.id
            new_xid_raw = context.args[0].strip()
            new_xid = new_xid_raw.lstrip("@")
            if not validate_twitter_handle(new_xid):
                await self._reply(update, "❌ Invalid Twitter handle format.")
                return
            try:
                mapped = await self.db_manager.get_tg_by_xid(new_xid)
            except Exception:
                mapped = None
            if (mapped is None) or (int(mapped) == int(user.id)):
                # Auto-approve: set immediately
                try:
                    await self.db_manager.update_user_data(
                        chat_id,
                        user.id,
                        {"tg_username": (user.username or ""), "x_username": f"@{new_xid}"},
                    )
                    try:
                        await self.db_manager.deny_pending_xid(user.id)
                    except Exception:
                        pass
                    await self._reply(update, f"✅ XID updated to '@{new_xid}'.")
                    try:
                        await safe_send_dm(context.bot, user.id, f"Your XID was updated to '@{new_xid}'.")
                    except Exception:
                        pass
                except Exception:
                    await self._reply(update, "❌ Error updating XID. Please try again later.")
                return
            # Conflict: queue for admin approval
            await self.db_manager.set_pending_xid(user.id, user.username or "", new_xid)
            await self._reply(
                update,
                f"⏳ Your change request to '@{new_xid}' is pending admin review (handle in use).",
            )
            try:
                await safe_send_dm(
                    context.bot,
                    user.id,
                    f"Your XID change request to '@{new_xid}' is pending admin approval.",
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error in handle_xid: {e}")
            await self._reply(update, "❌ Error processing XID change.")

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
            header = f"📖 **User Manual**\n\n**Current Mode:** {group_mode.title()}\n\n"
            doc = self._read_file("bot/docs/USER_GUIDE.md")
            parts = []
            for h in ["### Essential Commands", "### Payment Commands", "### Group Subscriptions"]:
                sec = self._extract_section(doc, h)
                if sec:
                    parts.append(sec)
            manual_text = header + ("\n\n".join(parts) if parts else (doc[:2500] if doc else "Use /rules for engagement rules and /commands for a quick index."))
            manual_text_html = self._md_to_html(manual_text)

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
                update, manual_text_html, reply_markup=reply_markup, parse_mode="HTML"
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
                "• /xid @handle — Set/change X handle (auto-approve when available)\n"
                "• /changexid @handle — Alias to set/change X handle\n"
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
            import config
            support_username = config.CREATOR_USERNAME or ""
            if not support_username:
                support_username = "support"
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
            doc_rules = self._read_file("bot/docs/RULES.md")
            rules_text = doc_rules or "📋 **Engagement Rules**\n\nUse /manual for full guide."
            rules_html = self._md_to_html(rules_text)

            keyboard = [
                [
                    InlineKeyboardButton("📖 Manual", callback_data="show_manual"),
                    InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await self._reply(
                update, rules_html, reply_markup=reply_markup, parse_mode="HTML"
            )

        except Exception as e:
            logger.error(f"Error in handle_rules: {e}")
            await self._reply(update, "❌ Error loading rules.")

    def _read_file(self, path: str) -> str:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            return ""

    def _extract_section(self, text: str, heading: str) -> str:
        try:
            if not text:
                return ""
            idx = text.find(heading)
            if idx < 0:
                return ""
            end = text.find("\n### ", idx + len(heading))
            if end < 0:
                end = len(text)
            return text[idx:end].strip()
        except Exception:
            return ""

    def _md_to_html(self, text: str) -> str:
        try:
            import re as _re
            # Escape HTML first
            text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            # Code blocks ```...```
            text = _re.sub(r"```([\s\S]*?)```", lambda m: f"<pre>{m.group(1)}</pre>", text)
            # Inline code `...`
            text = _re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
            # Bold **...**
            text = _re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
            # Headings # and ## -> bold
            lines = []
            for line in text.splitlines():
                if line.startswith("# "):
                    lines.append(f"<b>{line[2:].strip()}</b>")
                elif line.startswith("## "):
                    lines.append(f"<b>{line[3:].strip()}</b>")
                elif line.startswith("- "):
                    lines.append(f"• {line[2:]}")
                else:
                    lines.append(line)
            return "\n".join(lines)
        except Exception:
            return text
