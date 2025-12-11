import logging
from telegram import Update
from telegram.ext import ContextTypes
from config import ADMIN_IDS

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
            if chat.type in ["group", "supergroup"]:
                old_status = getattr(getattr(mc, "old_chat_member", None), "status", None)
                new_status = getattr(getattr(mc, "new_chat_member", None), "status", None)
                if new_status == "administrator" and old_status in ["left", "kicked", "restricted", "member"]:
                    try:
                        await self.db_manager.add_group(chat.id, chat.title or "Unknown")
                    except Exception as e:
                        logger.error(f"Failed to register group {chat.id}: {e}")

                    adder = getattr(mc, "from_user", None)
                    added_by_text = "Unknown"
                    if adder:
                        uname = getattr(adder, "username", None)
                        if uname:
                            added_by_text = f"@{uname}"
                        else:
                            uid = getattr(adder, "id", None)
                            added_by_text = str(uid) if uid is not None else "Unknown"
                    try:
                        if adder and getattr(adder, "id", None) is not None:
                            await self.db_manager.set_group_registrar(int(chat.id), int(adder.id))
                    except Exception:
                        pass
                    try:
                        await self.db_manager.start_group_trial(int(chat.id))
                    except Exception:
                        pass

                    for admin_id in ADMIN_IDS:
                        try:
                            await context.bot.send_message(
                                chat_id=admin_id,
                                text=(
                                    "⚠️ New group detected!\n"
                                    f"• Title: {chat.title}\n"
                                    f"• ID: {chat.id}\n"
                                    f"• Added by: {added_by_text}\n\n"
                                    f"Use /approvegroup {chat.id} to approve this group."
                                ),
                            )
                        except Exception as e:
                            logger.error(f"Failed to notify admin {admin_id}: {e}")

                    try:
                        await context.bot.send_message(
                            chat_id=chat.id,
                            text=(
                                "👋 Hello! This group has been registered.\n\n"
                                "🚫 You can't start a session or process drops until an admin approves it."
                            ),
                        )
                    except Exception as e:
                        logger.error(f"Failed to send pending approval message to group {chat.id}: {e}")
        except Exception as e:
            logger.error(f"Error in on_my_chat_member: {e}")
