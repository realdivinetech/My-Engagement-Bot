"""
Session management command handlers.
"""

import logging
from telegram import Update
from telegram.ext import ContextTypes
from ..services.session_service import SessionService
from ..services.topic_service import TopicService
from ..database.db_manager import DatabaseManager
import asyncio


logger = logging.getLogger(__name__)


class SessionHandlers:
    """Handlers for session-related commands."""

    def __init__(
        self,
        db: DatabaseManager,
        session_service: SessionService,
        topic_service: TopicService,
        admin_ids: list,
    ):
        """
        Initialize session handlers.

        Args:
            db: Database manager
            session_service: Session service instance
            topic_service: Topic service instance
            admin_ids: List of admin user IDs
        """
        self.db = db
        self.session_service = session_service
        self.topic_service = topic_service
        self.admin_ids = admin_ids
        # Reminder tasks keyed by chat_id
        self._reminder_tasks = {}

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        msg = update.effective_message
        if not msg:
            return
        await msg.reply_text(text, **kwargs)

    def is_admin(self, user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in self.admin_ids

    async def cmd_startsession(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ):
        """
        Start a new engagement session.
        Command: /startsession [minutes]
        """
        chat = update.effective_chat

        from ..utils.admin_check import admin_only

        if not await admin_only(update, context):
            return

        if chat.type not in ["group", "supergroup"]:
            return await self._reply(update, "❌ This command must be used in a group.")

        # Check if group is approved
        if not await self.db.is_group_approved(chat.id):
            return await self._reply(
                update,
                "⚠️ This group is not authorized. Use /approvegroup to register it.",
            )

        # Detect topic
        msg = update.effective_message
        thread_id = getattr(msg, "message_thread_id", None) if msg else None

        # Check if session already active
        if await self.session_service.is_session_active(chat.id, thread_id):
            return await self._reply(update, "⚠️ A session is already active.")

        # Start session
        session_id = await self.session_service.start_session(
            chat.id, chat.title, thread_id
        )

        await self._reply(
            update, f"✅ Session {session_id} started! Drop your X links now."
        )

        uid = update.effective_user.id if update.effective_user else "unknown"
        logger.info(
            f"Session {session_id} started by {uid} in chat {chat.id}, topic {thread_id}"
        )

        try:
            rows = await self.db.get_pending_paid_drops_for_chat(chat.id)
        except Exception:
            rows = []
        if rows:
            for r in rows:
                try:
                    user_id = int(r.get("user_id"))
                except Exception:
                    user_id = None
                link = r.get("link")
                rid = r.get("id")
                try:
                    user_rec = await self.db.get_user_by_id(user_id) if user_id else None
                except Exception:
                    user_rec = None
                tg_username = (user_rec or {}).get("tg_username") if user_rec else None
                x_username = (user_rec or {}).get("x_username") if user_rec else None
                try:
                    await self.db.add_drop(
                        session_id,
                        chat.id,
                        user_id or 0,
                        tg_username or (str(user_id) if user_id else ""),
                        x_username,
                        str(link or ""),
                        thread_id,
                    )
                except Exception:
                    pass
                try:
                    if thread_id:
                        await context.bot.send_message(chat_id=chat.id, text=str(link or ""), message_thread_id=thread_id)
                    else:
                        await context.bot.send_message(chat_id=chat.id, text=str(link or ""))
                except Exception:
                    pass
                try:
                    if rid:
                        await self.db.mark_pending_paid_drop_processed(int(rid))
                except Exception:
                    pass

    async def cmd_endsession(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        End the active session.
        Command: /endsession
        """
        chat = update.effective_chat

        from ..utils.admin_check import admin_only

        if not await admin_only(update, context):
            return

        if chat.type not in ["group", "supergroup"]:
            return await self._reply(update, "❌ This command must be used in a group.")

        msg = update.effective_message
        thread_id = getattr(msg, "message_thread_id", None) if msg else None

        # Get active session (may be SessionModel, dict, or id)
        session = await self.session_service.get_active_session(chat.id, thread_id)

        if not session:
            return await self._reply(update, "⚠️ No active session to end.")

        if hasattr(session, "id"):
            sid = session.id
        elif isinstance(session, dict):
            sid = session.get("id") or session.get("session_id")
        else:
            try:
                sid = int(session)
            except Exception:
                return await self._reply(update, "❌ Unable to determine session id.")

        await self.session_service.end_session(sid, chat.id)
        await self.db.set_session_signout_active(sid, chat.id, True)
        await self._reply(
            update,
            "📢 Session ended. Signout period started! Say 'done' to sign out and earn +10 rep.",
        )

        uid = update.effective_user.id if update.effective_user else "unknown"
        logger.info(f"Session {sid} ended by {uid} in chat {chat.id}")

    # Backwards-compatible wrappers expected by main.py
    async def start_session(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Compatibility wrapper for /startsession command registration."""
        return await self.cmd_startsession(update, context)

    async def end_session(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Compatibility wrapper for /endsession command registration."""
        return await self.cmd_endsession(update, context)

    async def get_defaulters(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /defaulters command - show defaulters for relevant session."""
        try:
            chat = update.effective_chat
            msg = update.effective_message
            thread_id = getattr(msg, "message_thread_id", None) if msg else None
            session, label = await self.session_service.get_relevant_session(chat.id, thread_id)
            if not session:
                await self._reply(update, "⚠️ No session context found.")
                return
            sid = session.id if hasattr(session, "id") else (session.get("id") if isinstance(session, dict) else session)
            defaulters = await self.session_service.get_session_defaulters(chat.id, sid)
            if not defaulters:
                await self._reply(update, f"✅ No defaulters for {label or 'session'}.")
                return
            lines = [f"❌ Defaulters ({label or 'session'}):", ""]
            for d in defaulters[:50]:
                uname = d.get("username") or str(d.get("user_id"))
                lines.append(f"• @{uname}")
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup
            keyboard = [[InlineKeyboardButton("🚫 Ban Defaulters", callback_data="session_bandefaulters")], [InlineKeyboardButton("⬅️ Back", callback_data="admin_sessions")]]
            await self._reply(update, "\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as e:
            logger.error(f"Error in get_defaulters: {e}")
            await self._reply(update, "❌ Error retrieving defaulters.")

    async def get_session_stats(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /sessionstats command - placeholder implementation."""
        try:
            await self._reply(
                update, "📊 Session statistics are not available right now."
            )
        except Exception as e:
            logger.error(f"Error in get_session_stats: {e}")
            await self._reply(update, "❌ Error retrieving session statistics.")

    async def cmd_signout(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to start signout period for the active session (group or topic)."""
        chat = update.effective_chat

        from ..utils.admin_check import admin_only

        if not await admin_only(update, context):
            return

        if chat.type not in ["group", "supergroup"]:
            return await self._reply(update, "❌ This command must be used in a group.")

        msg = update.effective_message
        thread_id = getattr(msg, "message_thread_id", None) if msg else None
        session, stype = await self.session_service.get_relevant_session(
            chat.id, thread_id
        )
        if not session:
            return await self._reply(
                update, "⚠️ No session available to start signout for."
            )

        # Resolve session id from SessionModel, dict, or int
        if hasattr(session, "id"):
            session_id = session.id
        elif isinstance(session, dict):
            session_id = session.get("id") or session.get("session_id")
        else:
            try:
                session_id = int(session)
            except Exception:
                return await self._reply(update, "❌ Unable to determine session id.")

        await self.db.set_session_signout_active(session_id, chat.id, True)

        # Start reminder background task for this chat/session if not already running
        if chat.id not in self._reminder_tasks or self._reminder_tasks[chat.id].done():
            task = asyncio.create_task(
                self._reminder_loop(chat.id, session_id, context.bot)
            )
            self._reminder_tasks[chat.id] = task

        await self._reply(
            update,
            "⏳ Signout period started. Users may now sign out in the designated signout topic.",
        )

    async def cmd_stopsignout(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to stop signout period for the active session."""
        user = update.effective_user
        chat = update.effective_chat

        if not self.is_admin(user.id):
            return await self._reply(update, "❌ Only admins can stop signout.")

        if chat.type not in ["group", "supergroup"]:
            return await self._reply(update, "❌ This command must be used in a group.")

        session = await self.db.get_signout_active_session_obj(chat.id)
        if not session:
            return await self._reply(update, "⚠️ No signout period is active.")

        if hasattr(session, "id"):
            session_id = session.id
        elif isinstance(session, dict):
            session_id = session.get("id") or session.get("session_id")
        else:
            try:
                session_id = int(session)
            except Exception:
                return await self._reply(update, "❌ Unable to determine session id.")

        await self.db.set_session_signout_active(session_id, chat.id, False)

        # Cancel reminder loop if present
        task = self._reminder_tasks.pop(chat.id, None)
        if task and not task.done():
            task.cancel()

        await self._reply(update, "✅ Signout period stopped.")

    async def _reminder_loop(self, chat_id: int, session_id: int, bot) -> None:
        """Background loop that sends reminder DMs to defaulters while signout is active.

        Uses group `reminder_interval` (seconds) from group settings when available.
        """
        try:
            while True:
                # Check signout-active session rather than active session
                session_obj = await self.db.get_signout_active_session_obj(chat_id)
                if not session_obj:
                    break
                # Resolve id and signout flag
                if hasattr(session_obj, "id"):
                    active_id = session_obj.id
                    signout_active = getattr(session_obj, "signout_active", False)
                elif isinstance(session_obj, dict):
                    active_id = session_obj.get("id") or session_obj.get("session_id")
                    signout_active = session_obj.get("signout_active")
                else:
                    try:
                        active_id = int(session_obj)
                    except Exception:
                        break
                    signout_active = False

                if int(active_id) != int(session_id):
                    break
                if not signout_active:
                    break

                # Get reminder interval from group settings (seconds) or default 600s
                group = await self.db.get_group(chat_id)
                interval = None
                if group:
                    interval = group.get("reminder_interval")
                try:
                    interval = int(interval) if interval is not None else 600
                except Exception:
                    interval = 600

                # Compute defaulters
                defaulters = await self.session_service.get_session_defaulters(
                    chat_id, session_id
                )
                from ..utils.messaging import safe_send_dm

                for d in defaulters:
                    tg_id = d.get("user_id")
                    try:
                        await safe_send_dm(
                            bot,
                            tg_id,
                            "⏰ Reminder: Signout period is active — reply 'Done' in the signout topic to sign out and earn points.",
                            group_id=chat_id,
                        )
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass

                # Sleep for the configured interval
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.error(
                f"Error in reminder loop for chat {chat_id}, session {session_id}: {e}"
            )
        finally:
            # Cleanup task entry if exists
            try:
                t = self._reminder_tasks.get(chat_id)
                if t and t.done():
                    self._reminder_tasks.pop(chat_id, None)
            except Exception:
                pass
