import logging
from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


class GroupLifecycleHandlers:
    def __init__(self, db_manager):
        self.db_manager = db_manager

    async def on_my_chat_member(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            mc = update.my_chat_member
            if not mc:
                return
            chat = mc.chat
            # Bot added or promoted in a group
            if chat.type in ["group", "supergroup"]:
                # Register group
                try:
                    await self.db_manager.add_group(chat.id, chat.title or "Unknown")
                except Exception:
                    pass
                # Send onboarding message (new group detected template)
                try:
                    adder = getattr(mc, "from_user", None)
                    added_by = None
                    if adder:
                        uname = getattr(adder, "username", None)
                        if uname:
                            added_by = f"@{uname}"
                        else:
                            # Fall back to first/last name if username absent
                            first = getattr(adder, "first_name", "") or ""
                            last = getattr(adder, "last_name", "") or ""
                            name = (first + (" " + last if last else "")).strip()
                            added_by = (
                                name if name else str(getattr(adder, "id", "Unknown"))
                            )
                    msg = (
                        "⚠ New group detected!\n"
                        f"• Title: {chat.title or 'Unknown'}\n"
                        f"• ID: {chat.id}\n"
                        f"• Added by: {added_by or 'Unknown'}\n\n"
                        "Use /approvegroup in the group to approve this group."
                    )
                    await context.bot.send_message(chat_id=chat.id, text=msg)
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Error in on_my_chat_member: {e}")
