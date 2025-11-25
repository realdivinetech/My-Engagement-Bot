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
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Only admins can start sessions.")
        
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
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Only admins can end sessions.")
        
        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text("❌ This command must be used in a group.")
        
        thread_id = getattr(update.message, "message_thread_id", None)
        
        # Get active session
        session_id = await self.session_service.get_active_session(chat.id, thread_id)
        
        if not session_id:
            return await update.message.reply_text("⚠️ No active session to end.")
        
        # End session
        await self.session_service.end_session(session_id, chat.id)
        
        await update.message.reply_text(
            "📢 Session ended. Signout period started! Say 'done' to sign out and earn +10 rep."
        )
        
        logger.info(f"Session {session_id} ended by {user.id} in chat {chat.id}")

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