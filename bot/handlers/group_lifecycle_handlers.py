import logging
from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)

class GroupLifecycleHandlers:
    def __init__(self, db_manager):
        self.db_manager = db_manager

    async def on_my_chat_member(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            mc = update.my_chat_member
            if not mc:
                return
            chat = mc.chat
            # Bot added or promoted in a group
            if chat.type in ['group', 'supergroup']:
                # Register group
                try:
                    await self.db_manager.add_group(chat.id, chat.title or "Unknown")
                except Exception:
                    pass
                # Send onboarding message
                try:
                    await context.bot.send_message(
                        chat_id=chat.id,
                        text=(
                            "👋 Hello! I'm now in this group.\n\n"
                            "Admins should run /approvegroup to authorize this group for sessions.\n"
                            "Default mode is Session. You can:\n"
                            "• /topics — manage topics and modes\n"
                            "• /setsignout <topic_id> — set signout topic\n"
                            "• /setlinkscount <topic_id> <count> — set Links Mode requirements\n\n"
                            "Open /admin in DM to manage this group via the admin panel (select group)."
                        )
                    )
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Error in on_my_chat_member: {e}")

