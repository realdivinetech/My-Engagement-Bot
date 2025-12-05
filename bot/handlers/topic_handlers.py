"""
Topic handlers for the engagement bot.
Manages topic creation, configuration, and mode settings.
"""

import logging
from telegram import Update
from telegram.ext import ContextTypes

from ..database.db_manager import DatabaseManager
from ..services.topic_service import TopicService
from ..utils.constants import (
    MODE_SESSION,
    DEFAULT_LINKS_COUNT,
    MIN_LINKS_COUNT,
    MAX_LINKS_COUNT,
)
from ..utils.admin_check import admin_only

logger = logging.getLogger(__name__)


class TopicHandlers:
    """Handles topic-related commands and interactions."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.topic_service = TopicService(db_manager)

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        message = update.effective_message
        if not message:
            return
        await message.reply_text(text, **kwargs)

    async def handle_topics_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /topics command - show topic management interface."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            if getattr(chat, "type", None) not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return
            chat_id = chat.id

            # Get all topics for this group
            topics = await self.db_manager.get_group_topics(chat_id)
            group_info = await self.db_manager.get_group(chat_id)
            signout_topic_id = (group_info or {}).get("signout_topic_id")

            if not topics:
                await self._reply(
                    update,
                    "📋 **No Topics Found**\n\n"
                    "This group doesn't have any topics yet. Topics are created automatically "
                    "when users post in forum threads.\n\n"
                    "**Available Commands:**\n"
                    "• `/settopicmode <topic_id> <mode>` - Set topic mode\n"
                    "• `/setlinkscount <topic_id> <count>` - Set required reactions for links mode\n"
                    "• `/setsignout <topic_id>` - Set as signout topic",
                    parse_mode="Markdown",
                )
                return

            # Build topics list
            topics_text = "📋 **Topics in this Group:**\n\n"

            for topic in topics:
                topic_id = topic.get("topic_id")
                topic_name = topic.get("topic_name", f"Topic {topic_id}")
                mode = topic.get("mode", MODE_SESSION)
                approved = topic.get("approved", False)

                # Parse links count from mode
                links_count = None
                if mode.startswith("links:"):
                    try:
                        links_count = int(mode.split(":")[1])
                    except Exception:
                        links_count = DEFAULT_LINKS_COUNT

                status_emoji = "✅" if approved else "⏳"
                mode_text = mode
                if signout_topic_id and topic_id == signout_topic_id:
                    mode_text = "Signout Topic"
                elif links_count:
                    mode_text = f"Links Mode ({links_count} reactions required)"
                elif mode == MODE_SESSION:
                    mode_text = "Session Mode"

                topics_text += f"{status_emoji} **{topic_name}** (ID: {topic_id})\n"
                topics_text += f"   Mode: {mode_text}\n"
                status_text = (
                    "Approved (auto)" if approved else "Pending (auto-approve when mode/signout set)"
                )
                topics_text += f"   Status: {status_text}\n\n"

            topics_text += "**Management Commands:**\n"
            topics_text += (
                "• `/settopicmode <topic_id> session` - Set to session mode\n"
            )
            topics_text += "• `/settopicmode <topic_id> links` - Set to links mode\n"
            topics_text += (
                "• `/setlinkscount <topic_id> <count>` - Set reaction count (5-100)\n"
            )
            topics_text += "• `/setsignout <topic_id>` - Set as signout topic"
            topics_text += (
                "\n\n**Auto Approval:**\nTopics are automatically approved when you set their mode (session/links) or set them as signout."
            )

            await self._reply(update, topics_text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Error in handle_topics_command: {e}")
            await self._reply(update, "❌ Error loading topics list.")

    async def set_topic_mode(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /settopicmode command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 2:
                await self._reply(
                    update,
                    "**Usage:** `/settopicmode <topic_id> <mode>`\n\n"
                    "**Available Modes:**\n"
                    "• `session` - Users can drop links during active sessions\n"
                    "• `links` - Users must get reactions before dropping links\n\n"
                    "**Examples:**\n"
                    "• `/settopicmode 123 session`\n"
                    "• `/settopicmode 123 links`\n\n"
                    "**Note:** After setting links mode, use `/setlinkscount` to specify reaction count.",
                    parse_mode="Markdown",
                )
                return

            try:
                topic_id = int(context.args[0])
                mode = context.args[1].lower()
            except ValueError:
                await self._reply(update, "❌ Invalid topic ID. Must be a number.")
                return

            if mode not in ["session", "links"]:
                await self._reply(
                    update,
                    "❌ Invalid mode. Use `session` or `links`.",
                    parse_mode="Markdown",
                )
                return

            chat_id = update.effective_chat.id

            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                try:
                    await self.topic_service.register_topic(
                        topic_id, chat_id, auto_approve=True
                    )
                    topic = await self.topic_service.get_topic(topic_id, chat_id)
                except Exception:
                    topic = None
            if not topic:
                await self._reply(
                    update, f"❌ Topic {topic_id} not found in this group."
                )
                return

            # Set the mode
            if mode == "session":
                await self.topic_service.set_topic_mode(topic_id, chat_id, MODE_SESSION)
                await self._reply(
                    update,
                    f"✅ Topic **{topic_id}** set to **Session Mode**\n\n"
                    "Users can now drop links during active sessions.",
                    parse_mode="Markdown",
                )
            else:  # links mode
                # Get current links count or use default
                current_mode = topic.get("mode", "")
                links_count = DEFAULT_LINKS_COUNT
                if current_mode.startswith("links:"):
                    try:
                        links_count = int(current_mode.split(":")[1])
                    except Exception:
                        links_count = DEFAULT_LINKS_COUNT

                new_mode = f"links:{links_count}"
                await self.topic_service.set_topic_mode(topic_id, chat_id, new_mode)
                await self._reply(
                    update,
                    f"✅ Topic **{topic_id}** set to **Links Mode**\n\n"
                    f"Users need **{links_count} reactions** before they can drop links.\n\n"
                    f"Use `/setlinkscount {topic_id} <number>` to change the reaction count.",
                    parse_mode="Markdown",
                )

        except Exception as e:
            logger.error(f"Error in set_topic_mode: {e}")
            await self._reply(update, "❌ Error setting topic mode.")

    async def set_links_count(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setlinkscount command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 2:
                await self._reply(
                    update,
                    f"**Usage:** `/setlinkscount <topic_id> <count>`\n\n"
                    f"**Count Range:** {MIN_LINKS_COUNT}-{MAX_LINKS_COUNT}\n\n"
                    f"**Examples:**\n"
                    f"• `/setlinkscount 123 20` - Require 20 reactions\n"
                    f"• `/setlinkscount 123 50` - Require 50 reactions\n"
                    f"• `/setlinkscount 123 5` - Require 5 reactions (minimum)",
                    parse_mode="Markdown",
                )
                return

            try:
                topic_id = int(context.args[0])
                links_count = int(context.args[1])
            except ValueError:
                await self._reply(
                    update,
                    "❌ Invalid format. Both topic ID and count must be numbers.",
                )
                return

            if links_count < MIN_LINKS_COUNT or links_count > MAX_LINKS_COUNT:
                await self._reply(
                    update,
                    f"❌ Invalid count. Must be between {MIN_LINKS_COUNT} and {MAX_LINKS_COUNT}.",
                )
                return

            chat_id = update.effective_chat.id

            # Check if topic exists
            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                await self._reply(
                    update, f"❌ Topic {topic_id} not found in this group."
                )
                return

            # Set the new links mode with count
            new_mode = f"links:{links_count}"
            await self.topic_service.set_topic_mode(topic_id, chat_id, new_mode)

            await self._reply(
                update,
                f"✅ **Topic {topic_id} Updated**\n\n"
                f"Users now need **{links_count} reactions** before they can drop links.\n\n"
                f"**Current Mode:** Links Mode ({links_count} reactions required)",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in set_links_count: {e}")
            await self._reply(update, "❌ Error setting links count.")

    async def set_signout_topic(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setsignout command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "**Usage:** `/setsignout <topic_id>`\n\n"
                    "Sets a topic as the signout topic where users confirm "
                    "they've completed their engagement tasks.\n\n"
                    "**Example:** `/setsignout 456`",
                    parse_mode="Markdown",
                )
                return

            try:
                topic_id = int(context.args[0])
            except ValueError:
                await self._reply(update, "❌ Invalid topic ID. Must be a number.")
                return

            chat_id = update.effective_chat.id

            # Check if topic exists
            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                await self._reply(
                    update, f"❌ Topic {topic_id} not found in this group."
                )
                return

            # Set as signout topic
            await self.db_manager.set_signout_topic(chat_id, topic_id)
            try:
                await self.topic_service.approve_topic(topic_id, True)
            except Exception:
                pass

            await self._reply(
                update,
                f"✅ **Topic {topic_id} set as Signout Topic**\n\n"
                "Users will use this topic to confirm completion of their engagement tasks.",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in set_signout_topic: {e}")
            await self._reply(update, "❌ Error setting signout topic.")

    async def remove_topic_mode(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /removetopicmode command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "**Usage:** `/removetopicmode <topic_id>`\n\n"
                    "Resets topic to default session mode.\n\n"
                    "**Example:** `/removetopicmode 123`",
                    parse_mode="Markdown",
                )
                return

            try:
                topic_id = int(context.args[0])
            except ValueError:
                await self._reply(update, "❌ Invalid topic ID. Must be a number.")
                return

            chat_id = update.effective_chat.id

            # Check if topic exists
            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                await self._reply(
                    update, f"❌ Topic {topic_id} not found in this group."
                )
                return

            # Reset to session mode
            await self.topic_service.set_topic_mode(topic_id, chat_id, MODE_SESSION)

            await self._reply(
                update,
                f"✅ **Topic {topic_id} reset to Session Mode**\n\n"
                "Users can now drop links during active sessions.",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in remove_topic_mode: {e}")
            await self._reply(update, "❌ Error removing topic mode.")
