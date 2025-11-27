"""
Session management command handlers.
"""

import logging
from telegram import Update
from telegram.ext import ContextTypes
from ..services.session_service import SessionService
from ..services.topic_service import TopicService
from ..database.db_manager import DatabaseManager
from ..utils.constants import MODE_SESSION
import asyncio


logger = logging.getLogger(__name__)


class SessionHandlers:
    """Handlers for session-related commands."""
    
    def __init__(self, db: DatabaseManager, session_service: SessionService, 
                 topic_service: TopicService, admin_ids: list):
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
    
    def is_admin(self, user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in self.admin_ids
    
    async def cmd_startsession(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Start a new engagement session.
        Command: /startsession [minutes]
        """
        user = update.effective_user
        chat = update.effective_chat
        
        from ..utils.admin_check import admin_only
        if not await admin_only(update, context):
            return
        
        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text("❌ This command must be used in a group.")
        
        # Check if group is approved
        if not await self.db.is_group_approved(chat.id):
            return await update.message.reply_text(
                "⚠️ This group is not authorized. Use /approvegroup to register it."
            )
        
        # Detect topic
        thread_id = getattr(update.message, "message_thread_id", None)
        
        # Check if session already active
        if await self.session_service.is_session_active(chat.id, thread_id):
            return await update.message.reply_text("⚠️ A session is already active.")
        
        # Start session
        session_id = await self.session_service.start_session(
            chat.id, chat.title, thread_id
        )
        
        await update.message.reply_text(
            f"✅ Session {session_id} started! Drop your X links now."
        )
        
        logger.info(f"Session {session_id} started by {user.id} in chat {chat.id}, topic {thread_id}")
    
    async def cmd_endsession(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        End the active session.
        Command: /endsession
        """
        user = update.effective_user
        chat = update.effective_chat
        
        from ..utils.admin_check import admin_only
        if not await admin_only(update, context):
            return
        
        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text("❌ This command must be used in a group.")
        
        thread_id = getattr(update.message, "message_thread_id", None)
        
        # Get active session (may be SessionModel, dict, or id)
        session = await self.session_service.get_active_session(chat.id, thread_id)

        if not session:
            return await update.message.reply_text("⚠️ No active session to end.")

        if hasattr(session, 'id'):
            sid = session.id
        elif isinstance(session, dict):
            sid = session.get('id') or session.get('session_id')
        else:
            try:
                sid = int(session)
            except Exception:
                return await update.message.reply_text("❌ Unable to determine session id.")

        await self.session_service.end_session(sid, chat.id)
        await self.db.set_session_signout_active(sid, chat.id, True)
        await update.message.reply_text(
            "📢 Session ended. Signout period started! Say 'done' to sign out and earn +10 rep."
        )
        
        logger.info(f"Session {sid} ended by {user.id} in chat {chat.id}")

    # Backwards-compatible wrappers expected by main.py
    async def start_session(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Compatibility wrapper for /startsession command registration."""
        return await self.cmd_startsession(update, context)

    async def end_session(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Compatibility wrapper for /endsession command registration."""
        return await self.cmd_endsession(update, context)

    async def get_defaulters(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /defaulters command - placeholder implementation."""
        try:
            await update.message.reply_text("⚠️ Defaulters report is not available right now.")
        except Exception as e:
            logger.error(f"Error in get_defaulters: {e}")
            await update.message.reply_text("❌ Error retrieving defaulters.")

    async def get_session_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /sessionstats command - placeholder implementation."""
        try:
            await update.message.reply_text("📊 Session statistics are not available right now.")
        except Exception as e:
            logger.error(f"Error in get_session_stats: {e}")
            await update.message.reply_text("❌ Error retrieving session statistics.")

    async def cmd_signout(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to start signout period for the active session (group or topic)."""
        user = update.effective_user
        chat = update.effective_chat

        from ..utils.admin_check import admin_only
        if not await admin_only(update, context):
            return

        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text("❌ This command must be used in a group.")

        thread_id = getattr(update.message, "message_thread_id", None)
        session, stype = await self.session_service.get_relevant_session(chat.id, thread_id)
        if not session:
            return await update.message.reply_text("⚠️ No session available to start signout for.")

        # Resolve session id from SessionModel, dict, or int
        if hasattr(session, 'id'):
            session_id = session.id
        elif isinstance(session, dict):
            session_id = session.get('id') or session.get('session_id')
        else:
            try:
                session_id = int(session)
            except Exception:
                return await update.message.reply_text("❌ Unable to determine session id.")

        await self.db.set_session_signout_active(session_id, chat.id, True)

        # Start reminder background task for this chat/session if not already running
        if chat.id not in self._reminder_tasks or self._reminder_tasks[chat.id].done():
            task = asyncio.create_task(self._reminder_loop(chat.id, session_id, context.bot))
            self._reminder_tasks[chat.id] = task

        await update.message.reply_text("⏳ Signout period started. Users may now sign out in the designated signout topic.")

    async def cmd_stopsignout(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to stop signout period for the active session."""
        user = update.effective_user
        chat = update.effective_chat

        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Only admins can stop signout.")

        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text("❌ This command must be used in a group.")

        thread_id = getattr(update.message, "message_thread_id", None)
        session = await self.db.get_signout_active_session_obj(chat.id)
        if not session:
            return await update.message.reply_text("⚠️ No signout period is active.")

        if hasattr(session, 'id'):
            session_id = session.id
        elif isinstance(session, dict):
            session_id = session.get('id') or session.get('session_id')
        else:
            try:
                session_id = int(session)
            except Exception:
                return await update.message.reply_text("❌ Unable to determine session id.")

        await self.db.set_session_signout_active(session_id, chat.id, False)

        # Cancel reminder loop if present
        task = self._reminder_tasks.pop(chat.id, None)
        if task and not task.done():
            task.cancel()

        await update.message.reply_text("✅ Signout period stopped.")

    async def _reminder_loop(self, chat_id: int, session_id: int, bot) -> None:
        """Background loop that sends reminder DMs to defaulters while signout is active.

        Uses group `reminder_interval` (seconds) from group settings when available.
        """
        try:
            while True:
                # Check session still has signout active (resolve via SessionService)
                session_obj = await self.session_service.get_active_session(chat_id)
                if not session_obj:
                    break
                # Resolve id and signout flag
                if hasattr(session_obj, 'id'):
                    active_id = session_obj.id
                    signout_active = getattr(session_obj, 'signout_active', False)
                elif isinstance(session_obj, dict):
                    active_id = session_obj.get('id') or session_obj.get('session_id')
                    signout_active = session_obj.get('signout_active')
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
                    interval = group.get('reminder_interval')
                try:
                    interval = int(interval) if interval is not None else 600
                except Exception:
                    interval = 600

                # Compute defaulters
                defaulters = await self.session_service.get_session_defaulters(chat_id, session_id)
                from ..utils.messaging import safe_send_dm
                for d in defaulters:
                    tg_id = d.get('user_id')
                    try:
                        await safe_send_dm(
                            bot,
                            tg_id,
                            "⏰ Reminder: Signout period is active — reply 'Done' in the signout topic to sign out and earn points.",
                            group_id=chat_id
                        )
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass

                # Sleep for the configured interval
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.error(f"Error in reminder loop for chat {chat_id}, session {session_id}: {e}")
        finally:
            # Cleanup task entry if exists
            try:
                t = self._reminder_tasks.get(chat_id)
                if t and t.done():
                    self._reminder_tasks.pop(chat_id, None)
            except Exception:
                pass
