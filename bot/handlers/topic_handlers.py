"""
Topic management command handlers.
"""

import logging
import re
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..services.topic_service import TopicService
from ..database.db_manager import DatabaseManager
from ..utils.constants import MODE_SESSION, MODE_LINKS_20, MODE_LINKS_30


logger = logging.getLogger(__name__)


class TopicHandlers:
    """Handlers for topic-related commands."""
    
    def __init__(self, db: DatabaseManager, topic_service: TopicService, admin_ids: list):
        """
        Initialize topic handlers.
        
        Args:
            db: Database manager
            topic_service: Topic service instance
            admin_ids: List of admin user IDs
        """
        self.db = db
        self.topic_service = topic_service
        self.admin_ids = admin_ids
    
    def is_admin(self, user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in self.admin_ids
    
    async def cmd_topics(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        List all topics in the group.
        Command: /topics
        """
        user = update.effective_user
        chat = update.effective_chat
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Only admins can manage topics.")
        
        # Fetch all topics for this group
        # (Implementation would query database for all topics)
        
        await update.message.reply_text(
            "🧵 <b>Topics Management</b>\n\n"
            "Use buttons below to manage topics.",
            parse_mode="HTML"
        )
    
    async def cmd_settopicmode(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Set topic operating mode.
        Command: /settopicmode <mode>
        Usage: /settopicmode session
               /settopicmode links:20
               /settopicmode links:30
        """
        user = update.effective_user
        chat = update.effective_chat
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Admin only.")
        
        if chat.type not in ['group', 'supergroup']:
            return await update.message.reply_text(
                "⚠️ Use this command inside the topic you want to configure."
            )
        
        thread_id = getattr(update.message, "message_thread_id", None)
        if not thread_id:
            return await update.message.reply_text(
                "⚠️ You need to run this command in the topic thread."
            )
        
        if not context.args:
            return await update.message.reply_text(
                "Usage: /settopicmode <session|links:20|links:30>\n\n"
                "Modes:\n"
                "• session - Traditional session mode\n"
                "• links:20 - Requires 20 reactions before drop\n"
                "• links:30 - Requires 30 reactions before drop"
            )
        
        mode = context.args[0].lower()
        
        # Validate mode
        valid_modes = [MODE_SESSION, MODE_LINKS_20, MODE_LINKS_30]
        if mode not in valid_modes and not re.match(r"links:\d+", mode):
            return await update.message.reply_text(
                f"❌ Invalid mode. Valid modes: {', '.join(valid_modes)}"
            )
        
        # Register topic if not exists
        await self.topic_service.register_topic(thread_id, chat.id, f"Topic {thread_id}")
        
        # Set mode
        await self.topic_service.set_topic_mode(thread_id, chat.id, mode)
        
        # If session mode, ask for signout topic
        if mode == MODE_SESSION:
            await update.message.reply_text(
                f"✅ Topic {thread_id} set to mode '{mode}'.\n\n"
                "⚠️ For session mode, you should also set a signout topic using:\n"
                "/setsignouttopic <signout_topic_id>"
            )
        else:
            required = self.topic_service.parse_links_mode(mode)
            await update.message.reply_text(
                f"✅ Topic {thread_id} set to mode '{mode}'.\n\n"
                f"Users must react to {required} drops before they can drop their own link."
            )
    
    async def cmd_approvetopic(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Approve a topic for use.
        Command: /approvetopic <topic_id>
        """
        user = update.effective_user
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Admin only.")
        
        if not context.args:
            return await update.message.reply_text("Usage: /approvetopic <topic_id>")
        
        try:
            topic_id = int(context.args[0])
        except ValueError:
            return await update.message.reply_text("❌ Invalid topic ID.")
        
        await self.topic_service.approve_topic(topic_id, approved=True)
        
        await update.message.reply_text(f"✅ Topic {topic_id} approved successfully.")
    
    async def cmd_unapprovetopic(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Unapprove a topic.
        Command: /unapprovetopic <topic_id>
        """
        user = update.effective_user
        
        if not self.is_admin(user.id):
            return await update.message.reply_text("❌ Admin only.")
        
        if not context.args:
            return await update.message.reply_text("Usage: /unapprovetopic <topic_id>")
        
        try:
            topic_id = int(context.args[0])
        except ValueError:
            return await update.message.reply_text("❌ Invalid topic ID.")
        
        await self.topic_service.approve_topic(topic_id, approved=False)
        
        await update.message.reply_text(f"🔴 Topic {topic_id} unapproved.")