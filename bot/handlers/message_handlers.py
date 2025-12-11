"""
Message handlers for the engagement bot.
Handles drop processing, reaction detection, and message routing.
"""

import logging
from typing import Dict, Any, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..services.session_service import SessionService
from ..services.topic_service import TopicService
from ..services.reaction_service import ReactionService
from ..utils.constants import (
    SESSION_MODE,
    REACTION_20_MODE,
    REACTION_30_MODE,
    PAID_MODE,
    TWITTER_URL_PATTERNS,
    SIGNOUT_PATTERNS,
    DEFAULT_LINKS_COUNT,
)
from math import ceil
from ..utils.validators import validate_twitter_link, extract_twitter_handle
from ..utils.formatters import format_drop_message
from ..utils.admin_check import is_admin
from ..utils.messaging import safe_send_dm, safe_send_group_message_with_delete

logger = logging.getLogger(__name__)


class MessageHandlers:
    """Handles all message processing and routing."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.session_service = SessionService(db_manager)
        self.topic_service = TopicService(db_manager)
        self.reaction_service = ReactionService(db_manager)

    async def handle_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Main message handler - routes messages based on context."""
        try:
            message = update.effective_message
            if not message or not message.text:
                return

            chat_id = message.chat_id
            topic_id = getattr(message, "message_thread_id", None)

            group_info = await self.db_manager.get_group(chat_id)
            if not group_info:
                try:
                    title = getattr(update.effective_chat, "title", None) or "Unknown"
                    await self.db_manager.add_group(chat_id, title)
                    group_info = await self.db_manager.get_group(chat_id)
                except Exception:
                    return

            try:
                is_admin_msg = await is_admin(update.effective_user.id if update.effective_user else 0, chat_id, context)
            except Exception:
                is_admin_msg = False
            try:
                sub_active = await self.db_manager.is_group_subscription_active(chat_id)
            except Exception:
                sub_active = True
            try:
                free_mode = await self.db_manager.is_group_free_mode(chat_id)
            except Exception:
                free_mode = False
            if not sub_active and not free_mode and not is_admin_msg:
                return

            # Route based on topic vs group
            if topic_id:
                await self._handle_topic_message(update, context, topic_id)
            else:
                await self._handle_group_message(update, context)

        except Exception as e:
            logger.error(f"Error in handle_message: {e}")

    async def _handle_topic_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, topic_id: int
    ) -> None:
        """Handle messages in topics."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id

            # Get topic configuration
            topic_info = await self.db_manager.get_topic(topic_id, chat_id)
            if not topic_info:
                try:
                    await self.topic_service.register_topic(
                        topic_id, chat_id, auto_approve=True
                    )
                    topic_info = await self.db_manager.get_topic(topic_id, chat_id)
                except Exception:
                    topic_info = None
            if not topic_info or not topic_info.get("approved", False):
                return

            topic_mode = topic_info.get("mode", SESSION_MODE)

            # Handle based on topic mode
            try:
                logger.info(
                    f"Topic message route chat={chat_id} thread={topic_id} mode={topic_mode}"
                )
            except Exception:
                pass
            if topic_mode == SESSION_MODE:
                await self._handle_session_topic_message(
                    update, context, topic_id, topic_info
                )
            elif isinstance(topic_mode, str) and (
                topic_mode.startswith("links")
                or topic_mode in [REACTION_20_MODE, REACTION_30_MODE]
            ):
                await self._handle_reaction_topic_message(
                    update, context, topic_id, topic_info
                )
            elif topic_mode == PAID_MODE:
                await self._handle_session_topic_message(
                    update, context, topic_id, topic_info
                )

        except Exception as e:
            logger.error(f"Error in _handle_topic_message: {e}")

    async def _handle_group_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle messages in main group."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id

            # Get group configuration
            group_info = await self.db_manager.get_group(chat_id)
            group_mode = group_info.get("mode", SESSION_MODE)

            # Handle based on group mode
            if group_mode == SESSION_MODE:
                await self._handle_session_group_message(update, context)
            elif isinstance(group_mode, str) and (
                str(group_mode).startswith("links")
                or group_mode in [REACTION_20_MODE, REACTION_30_MODE]
            ):
                await self._handle_reaction_group_message(update, context)
            elif group_mode == PAID_MODE:
                await self._handle_session_group_message(update, context)

        except Exception as e:
            logger.error(f"Error in _handle_group_message: {e}")

    async def _handle_session_topic_message(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        topic_id: int,
        topic_info: Dict,
    ) -> None:
        """Handle messages in session mode topics."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            text = message.text.strip()

            # Check if this is signout topic (from group settings)
            group_info = await self.db_manager.get_group(chat_id)
            signout_topic_id = (group_info or {}).get("signout_topic_id")

            if signout_topic_id and topic_id == signout_topic_id:
                # Handle signout
                if any(pattern in text.lower() for pattern in SIGNOUT_PATTERNS):
                    await self._process_signout(update, context, topic_id)
                return

            if validate_twitter_link(text):
                # Block during signout-active
                try:
                    signout_session = await self.db_manager.get_signout_active_session(
                        chat_id
                    )
                    if signout_session:
                        try:
                            await message.delete()
                        except Exception:
                            logger.exception("Failed to delete message for username conflict")
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "⚠️ You can’t drop a link while signout is active.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        return
                except Exception:
                    pass
                session = await self.session_service.get_active_session(
                    chat_id, topic_id
                )
                if not session:
                    try:
                        await message.delete()
                    except Exception:
                        pass
                    try:
                        await safe_send_dm(
                            context.bot,
                            user_id,
                            "⚠️ No active session right now.",
                            group_id=chat_id,
                            mention_username=(
                                f"@{message.from_user.username}"
                                if message.from_user.username
                                else None
                            ),
                        )
                    except Exception:
                        pass
                    return
                await self._process_drop(
                    update,
                    context,
                    text,
                    topic_id=topic_id,
                    delete_original=False,
                    resend_structured=False,
                    session_id=(
                        session.id
                        if hasattr(session, "id")
                        else (session.get("id") if isinstance(session, dict) else None)
                    ),
                    reject_tracking=True,
                )

        except Exception as e:
            logger.error(f"Error in _handle_session_topic_message: {e}")

    async def _handle_reaction_topic_message(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        topic_id: int,
        topic_info: Dict,
    ) -> None:
        """Handle messages in reaction mode topics."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            text = message.text.strip()

            # Check for Twitter links
            if validate_twitter_link(text):
                topic_mode = topic_info.get("mode")
                required_reactions = DEFAULT_LINKS_COUNT
                try:
                    logger.info(
                        f"Links topic drop detected chat={chat_id} thread={topic_id} mode={topic_mode}"
                    )
                except Exception:
                    pass
                try:
                    if isinstance(topic_mode, str):
                        if topic_mode.startswith("links:"):
                            required_reactions = int(topic_mode.split(":")[1])
                        elif topic_mode == "links":
                            required_reactions = DEFAULT_LINKS_COUNT
                        elif topic_mode == REACTION_20_MODE:
                            required_reactions = 20
                        elif topic_mode == REACTION_30_MODE:
                            required_reactions = 30
                except Exception:
                    required_reactions = DEFAULT_LINKS_COUNT
                # Bootstrap grace: allow first ceil(1.2 * required) accepted drops without reaction requirement
                bootstrap_count = ceil(required_reactions * 1.2)
                accepted_so_far = await self.db_manager.get_accepted_drops_in_topic(
                    chat_id, topic_id
                )
                try:
                    logger.info(
                        f"Links topic counters chat={chat_id} thread={topic_id} required={required_reactions} accepted_so_far={accepted_so_far}"
                    )
                except Exception:
                    pass

                if accepted_so_far < bootstrap_count:
                    try:
                        logger.info(
                            f"Links topic bootstrap accept chat={chat_id} thread={topic_id}"
                        )
                    except Exception:
                        pass
                    await self._process_drop(
                        update,
                        context,
                        text,
                        topic_id=topic_id,
                        delete_original=True,
                        resend_structured=True,
                        clean_tracking=True,
                        add_reaction_button=True,
                        required_reactions=required_reactions,
                        skip_xid_checks=True,
                    )
                    await self.reaction_service.reset_user_reactions(
                        chat_id, user_id, topic_id
                    )
                    return

                # Check if user has enough reactions
                user_reactions = await self.reaction_service.get_user_reaction_count(
                    chat_id, user_id, topic_id
                )

                if user_reactions >= required_reactions:
                    try:
                        logger.info(
                            f"Links topic accept by reactions chat={chat_id} thread={topic_id} user_reactions={user_reactions}"
                        )
                    except Exception:
                        pass
                    await self._process_drop(
                        update,
                        context,
                        text,
                        topic_id=topic_id,
                        delete_original=True,
                        resend_structured=True,
                        clean_tracking=True,
                        add_reaction_button=True,
                        required_reactions=required_reactions,
                        skip_xid_checks=True,
                    )
                    # Reset reaction count after successful drop
                    await self.reaction_service.reset_user_reactions(
                        chat_id, user_id, topic_id
                    )
                else:
                    try:
                        logger.info(
                            f"Links topic insufficient reactions chat={chat_id} thread={topic_id} user_reactions={user_reactions} needed={required_reactions - user_reactions}"
                        )
                    except Exception:
                        pass
                    needed = required_reactions - user_reactions
                    await message.reply_text(
                        f"❌ Engage on {needed} more links before you can drop a link.",
                        quote=True,
                    )
                    # Delete the message
                    try:
                        await message.delete()
                    except Exception:
                        pass

        except Exception as e:
            logger.error(f"Error in _handle_reaction_topic_message: {e}")

    async def _handle_paid_topic_message(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        topic_id: int,
        topic_info: Dict,
    ) -> None:
        """Handle messages in paid mode topics."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            text = message.text.strip()

            # Check for Twitter links
            if validate_twitter_link(text):
                # Check if user has paid for drop permission
                has_permission = await self.db_manager.check_paid_drop_permission(
                    chat_id, user_id, topic_id
                )

                if has_permission:
                    await self._process_drop(
                        update,
                        context,
                        text,
                        topic_id,
                        clean_tracking=True,
                        add_reaction_button=True,
                    )
                    # Remove permission after use
                    await self.db_manager.use_paid_drop_permission(
                        chat_id, user_id, topic_id
                    )
                else:
                    keyboard = [
                        [
                            InlineKeyboardButton(
                                "💰 Buy Drop Permission",
                                callback_data=f"buy_drop_{topic_id}",
                            )
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)

                    await message.reply_text(
                        "❌ You need to purchase drop permission for Drops.\n"
                        "Click the button below to buy access.",
                        reply_markup=reply_markup,
                        quote=True,
                    )
                    # Delete the message
                    try:
                        await message.delete()
                    except Exception:
                        pass

        except Exception as e:
            logger.error(f"Error in _handle_paid_topic_message: {e}")

    async def _handle_session_group_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle messages in session mode group."""
        try:
            message = update.effective_message
            if not message or not message.text:
                return
            text = message.text.strip()

            if validate_twitter_link(text):
                chat_id = message.chat_id
                user_id = message.from_user.id
                # Block during signout-active
                try:
                    signout_session = await self.db_manager.get_signout_active_session(
                        chat_id
                    )
                    if signout_session:
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "⚠️ You can’t drop a link while signout is active.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        return
                except Exception:
                    pass
                session = await self.session_service.get_active_session(chat_id)
                if not session:
                    try:
                        has_paid = await self.db_manager.check_paid_drop_permission(chat_id, user_id)
                    except Exception:
                        has_paid = False
                    if has_paid:
                        try:
                            await self.db_manager.add_pending_paid_drop(chat_id, user_id, text)
                        except Exception:
                            pass
                        try:
                            await self.db_manager.use_paid_drop_permission(chat_id, user_id)
                        except Exception:
                            pass
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "✅ Your paid drop has been queued and will be posted automatically when a session starts.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        return
                    else:
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "⚠️ No active session right now.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        return
                await self._process_drop(
                    update,
                    context,
                    text,
                    delete_original=False,
                    resend_structured=False,
                    session_id=(
                        session.id
                        if hasattr(session, "id")
                        else (session.get("id") if isinstance(session, dict) else None)
                    ),
                )

        except Exception as e:
            logger.error(f"Error in _handle_session_group_message: {e}")

    async def _handle_reaction_group_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle messages in reaction mode group."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            text = message.text.strip()

            # Check for Twitter links
            if validate_twitter_link(text):
                group_info = await self.db_manager.get_group(chat_id)
                group_mode = group_info.get("mode")
                required_reactions = DEFAULT_LINKS_COUNT
                try:
                    if isinstance(group_mode, str):
                        if str(group_mode).startswith("links:"):
                            required_reactions = int(str(group_mode).split(":")[1])
                        elif group_mode == "links":
                            required_reactions = DEFAULT_LINKS_COUNT
                        elif group_mode == REACTION_20_MODE:
                            required_reactions = 20
                        elif group_mode == REACTION_30_MODE:
                            required_reactions = 30
                except Exception:
                    required_reactions = DEFAULT_LINKS_COUNT

                # Bootstrap grace: first ceil(1.2 * required) accepted drops in group without reactions
                bootstrap_count = ceil(required_reactions * 1.2)
                accepted_so_far = await self.db_manager.get_accepted_drops_in_group(
                    chat_id
                )
                if accepted_so_far < bootstrap_count:
                    await self._process_drop(
                        update,
                        context,
                        text,
                        delete_original=True,
                        resend_structured=True,
                        clean_tracking=True,
                        add_reaction_button=True,
                        required_reactions=required_reactions,
                    )
                    await self.reaction_service.reset_user_reactions(chat_id, user_id)
                    return

                # Check if user has enough reactions
                user_reactions = await self.reaction_service.get_user_reaction_count(
                    chat_id, user_id
                )

                if user_reactions >= required_reactions:
                    await self._process_drop(
                        update,
                        context,
                        text,
                        delete_original=True,
                        resend_structured=True,
                        clean_tracking=True,
                        add_reaction_button=True,
                        required_reactions=required_reactions,
                    )
                    # Reset reaction count after successful drop
                    await self.reaction_service.reset_user_reactions(chat_id, user_id)
                else:
                    needed = required_reactions - user_reactions
                    await message.reply_text(
                        f"❌ Engage on {needed} more links before you can drop a link.",
                        quote=True,
                    )
                    # Delete the message
                    try:
                        await message.delete()
                    except Exception:
                        pass

        except Exception as e:
            logger.error(f"Error in _handle_reaction_group_message: {e}")

    async def _handle_paid_group_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle messages in paid mode group."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            text = message.text.strip()

            # Check for Twitter links
            if validate_twitter_link(text):
                # Check if user has paid for drop permission
                has_permission = await self.db_manager.check_paid_drop_permission(
                    chat_id, user_id
                )

                if has_permission:
                    await self._process_drop(
                        update,
                        context,
                        text,
                        delete_original=True,
                        resend_structured=True,
                    )
                    # Remove permission after use
                    await self.db_manager.use_paid_drop_permission(chat_id, user_id)
                else:
                    keyboard = [
                        [
                            InlineKeyboardButton(
                                "💰 Buy Drop Permission", callback_data="buy_drop"
                            )
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)

                    await message.reply_text(
                        "❌ You need to purchase drop permission.\n"
                        "Click the button below to buy access.",
                        reply_markup=reply_markup,
                        quote=True,
                    )
                    # Delete the message
                    try:
                        await message.delete()
                    except Exception:
                        pass

        except Exception as e:
            logger.error(f"Error in _handle_paid_group_message: {e}")

    async def _process_drop(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        link: str,
        topic_id: Optional[int] = None,
        delete_original: bool = True,
        resend_structured: bool = True,
        session_id: Optional[int] = None,
        reject_tracking: bool = False,
        clean_tracking: bool = False,
        add_reaction_button: bool = False,
        required_reactions: Optional[int] = None,
        skip_xid_checks: bool = False,
    ) -> None:
        """Process a Twitter link drop."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id
            tg_username = message.from_user.username or message.from_user.first_name
            try:
                logger.info(
                    f"Process drop flags chat={chat_id} topic={topic_id} delete_original={delete_original} resend_structured={resend_structured} clean_tracking={clean_tracking} reject_tracking={reject_tracking} add_reaction_button={add_reaction_button}"
                )
            except Exception:
                pass

            # Ignore admin drops entirely (do not record)
            try:
                if await is_admin(user_id, chat_id, context):
                    try:
                        await message.delete()
                    except Exception:
                        pass
                    return
            except Exception:
                # If admin check fails, proceed normally
                pass

            # Reject messages containing multiple Twitter/X links
            try:
                text_full = (message.text or "").strip()
                import re

                matches = []
                for pattern in TWITTER_URL_PATTERNS:
                    matches.extend(re.findall(pattern, text_full))
                # Deduplicate matches by string equality
                unique = list({m for m in matches})
                if len(unique) > 1:
                    try:
                        await message.delete()
                    except Exception:
                        pass
                    try:
                        await safe_send_dm(
                            context.bot,
                            user_id,
                            "❌ Please send exactly one X/Twitter link per message.",
                            group_id=chat_id,
                            mention_username=(
                                f"@{message.from_user.username}"
                                if message.from_user.username
                                else None
                            ),
                        )
                    except Exception:
                        pass
                    return
            except Exception:
                pass

            # Block banned users from dropping
            try:
                active_bans = await self.db_manager.get_active_bans(chat_id)
                banned_ids = {b.get("tg_id") for b in (active_bans or [])}
                if int(user_id) in banned_ids:
                    try:
                        await message.delete()
                    except Exception:
                        pass
                    try:
                        await safe_send_dm(
                            context.bot,
                            user_id,
                            "🚫 You are currently banned in this group. You cannot drop links.",
                            group_id=chat_id,
                            mention_username=(
                                f"@{message.from_user.username}"
                                if message.from_user.username
                                else None
                            ),
                        )
                    except Exception:
                        pass
                    return
            except Exception:
                pass

            # Require bot DM availability for first-time droppers in this group
            try:
                prior = await self.db_manager.get_user_drops_scoped(chat_id, user_id, limit=1)
                if not prior:
                    ok = await safe_send_dm(
                        context.bot,
                        user_id,
                        "👋 To participate, you must start me in DM so I can notify you during sessions. If you see this, you're good!",
                        group_id=chat_id,
                        mention_username=(
                            f"@{message.from_user.username}" if message.from_user.username else None
                        ),
                    )
                    if not ok:
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_group_message_with_delete(
                                context,
                                int(user_id),
                                "⚠️ You must start me in DM to drop links. Open my profile and tap Start.",
                                chat_id,
                                getattr(message, "message_id", None),
                            )
                        except Exception:
                            pass
                        return
            except Exception:
                pass

            try:
                from urllib.parse import urlparse, urlunparse

                parsed = urlparse(link.strip())
                if parsed.query:
                    if reject_tracking:
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "❌ Your link contains tracking parameters and was removed. Please share a clean X/Twitter link.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        return
                    if clean_tracking:
                        original_link = link
                        link = urlunparse(
                            (
                                parsed.scheme,
                                parsed.netloc,
                                parsed.path,
                                parsed.params,
                                "",
                                parsed.fragment,
                            )
                        )
                        try:
                            logger.info(
                                f"Cleaned tracking chat={chat_id} topic={topic_id} from={original_link} to={link}"
                            )
                        except Exception:
                            pass
            except Exception:
                pass

            # Extract Twitter handle from link
            twitter_handle = extract_twitter_handle(link)
            try:
                from ..utils.validators import extract_tweet_id

                status_id = extract_tweet_id(link) if link else None
            except Exception:
                status_id = None

            # Get user data
            user_data = await self.db_manager.get_user_data(chat_id, user_id)
            user_handle = user_data.get("twitter_handle") if user_data else None

            # Anti-scam: if the link's XID is mapped to a different TG account, reject or ban
            if twitter_handle and not skip_xid_checks:
                try:
                    mapped_tg_id = await self.db_manager.get_tg_by_xid(twitter_handle)
                except Exception:
                    mapped_tg_id = None
                if mapped_tg_id and int(mapped_tg_id) != int(user_id):
                    restricted_owner = False
                    try:
                        cm = await context.bot.get_chat_member(chat_id, int(mapped_tg_id))
                        try:
                            status = getattr(cm, "status", None)
                        except Exception:
                            status = None
                        if status in {"kicked", "restricted"}:
                            restricted_owner = True
                        else:
                            try:
                                perms = getattr(cm, "permissions", None)
                                if perms and hasattr(perms, "can_send_messages") and perms.can_send_messages is False:
                                    restricted_owner = True
                            except Exception:
                                pass
                    except Exception:
                        restricted_owner = False
                    if restricted_owner:
                        try:
                            await context.bot.ban_chat_member(chat_id, int(user_id))
                        except Exception:
                            pass
                        try:
                            owner_rec = await self.db_manager.get_user_by_id(int(mapped_tg_id))
                            owner_username = (owner_rec or {}).get("tg_username")
                            await self.db_manager.record_scam_current(
                                chat_id,
                                session_id,
                                int(user_id),
                                tg_username or "",
                                int(mapped_tg_id),
                                owner_username or "",
                                f"@{twitter_handle}" if twitter_handle else None,
                                "owner_restricted",
                            )
                        except Exception:
                            pass
                        try:
                            await safe_send_group_message_with_delete(
                                context,
                                int(user_id),
                                f"🚫 Your link for '@{twitter_handle}' was deleted because it is linked to a restricted account in this group. You have been banned. Appeal with an admin.",
                                chat_id,
                                getattr(message, "message_id", None),
                            )
                        except Exception:
                            pass
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await self.db_manager.add_reputation_points(user_id, -50)
                        except Exception:
                            pass
                        return
                    else:
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await self.db_manager.record_deleted_link_current(
                                chat_id,
                                session_id,
                                int(user_id),
                                tg_username or "",
                                f"@{twitter_handle}" if twitter_handle else None,
                                link,
                                "ownership_conflict",
                                getattr(message, "message_id", None),
                            )
                        except Exception:
                            pass
                        try:
                            await safe_send_group_message_with_delete(
                                context,
                                int(user_id),
                                f"❌ The link for '@{twitter_handle}' is already associated with another Telegram account.",
                                chat_id,
                                getattr(message, "message_id", None),
                            )
                        except Exception:
                            pass
                        try:
                            await self.db_manager.add_reputation_points(user_id, -5)
                        except Exception:
                            pass
                        return
                # If user already has a registered XID and it mismatches link's handle, reject
                try:
                    registered_xid = await self.db_manager.get_user_registered_xid(
                        user_id
                    )
                    if registered_xid:
                        registered_x = str(registered_xid).lstrip("@").lower()
                        link_handle = str(twitter_handle).lstrip("@").lower()
                        if registered_x and link_handle and registered_x != link_handle:
                            try:
                                await message.delete()
                            except Exception:
                                pass
                            try:
                                await safe_send_dm(
                                    context.bot,
                                    user_id,
                                    "⚠️ Your link’s X handle differs from your registered X ID. Use /changexid to update it.",
                                    group_id=chat_id,
                                    mention_username=(
                                        f"@{message.from_user.username}"
                                        if message.from_user.username
                                        else None
                                    ),
                                )
                            except Exception:
                                pass
                            return
                except Exception:
                    pass

            # Enforce max drops per session when session_id provided
            if session_id is not None:
                try:
                    group_info = await self.db_manager.get_group(chat_id)
                    max_drops = (group_info or {}).get("max_drops_per_session") or 1
                    user_drops_count = await self.db_manager.get_user_drop_count(
                        session_id, chat_id, user_id
                    )
                    if user_drops_count >= int(max_drops):
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                f"❌ You have reached the allowed drops for this session ({max_drops}).",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            pass
                        try:
                            await self.db_manager.add_reputation_points(user_id, -5)
                        except Exception:
                            pass
                        return
                except Exception:
                    pass
                # Duplicate drop check for same tweet id in this session
                if status_id:
                    try:
                        is_duplicate = await self.db_manager.has_duplicate_drop(
                            session_id, chat_id, status_id
                        )
                        if is_duplicate:
                            try:
                                await message.delete()
                            except Exception:
                                pass
                            try:
                                await safe_send_dm(
                                    context.bot,
                                    user_id,
                                    "❌ Duplicate drop detected for this session. Your link was removed.",
                                    group_id=chat_id,
                                    mention_username=(
                                        f"@{message.from_user.username}"
                                        if message.from_user.username
                                        else None
                                    ),
                                )
                            except Exception:
                                pass
                            try:
                                await self.db_manager.add_reputation_points(user_id, -5)
                            except Exception:
                                pass
                            return
                    except Exception:
                        pass

            # Delete original only when requested
            if delete_original:
                try:
                    await message.delete()
                except Exception:
                    pass

            # Create structured drop message
            x_username = user_handle or twitter_handle
            if (not user_handle) and twitter_handle:
                try:
                    await self.db_manager.update_user_data(
                        chat_id,
                        user_id,
                        {"tg_username": tg_username, "twitter_handle": twitter_handle},
                    )
                except Exception:
                    pass
            try:
                if tg_username:
                    record = await self.db_manager.get_user_by_username(tg_username)
                    if record and int(record.get("tg_id")) != int(user_id):
                        try:
                            await message.delete()
                        except Exception:
                            pass
                        try:
                            await safe_send_dm(
                                context.bot,
                                user_id,
                                "❌ Your Telegram username is already associated with another account in this bot.",
                                group_id=chat_id,
                                mention_username=(
                                    f"@{message.from_user.username}"
                                    if message.from_user.username
                                    else None
                                ),
                            )
                        except Exception:
                            logger.exception("Failed to send DM for username conflict")
                        try:
                            await self.db_manager.add_reputation_points(user_id, -5)
                        except Exception:
                            logger.exception("Failed to adjust reputation for username conflict")
                        return
            except Exception:
                logger.exception("Error validating username mapping")

            # Save drop to database
            if session_id is not None:
                drop_id = await self.db_manager.add_drop(
                    session_id,
                    chat_id,
                    user_id,
                    tg_username,
                    x_username or "",
                    link,
                    topic_id,
                )
                await self.db_manager.update_drop(
                    drop_id, {"message_id": message.message_id, "accepted": 1}
                )
            else:
                drop_id = await self.db_manager.add_drop_simple(
                    chat_id, user_id, tg_username, x_username, link, topic_id
                )

            # Build drop data for formatting
            drop_data: Dict[str, Any] = {
                "user_id": user_id,
                "username": tg_username,
                "twitter_handle": x_username,
                "link": link,
                "topic_id": topic_id,
            }
            if resend_structured:
                formatted_message = format_drop_message(drop_data)
                keyboard = None
                if add_reaction_button:
                    keyboard = InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "✔ I engaged", callback_data=f"nreact:{drop_id}"
                                ),
                                InlineKeyboardButton(
                                    "👥 Engagers",
                                    callback_data=f"view_reactors:{drop_id}",
                                ),
                            ]
                        ]
                    )
                if topic_id:
                    sent_message = await context.bot.send_message(
                        chat_id=chat_id,
                        message_thread_id=topic_id,
                        text=formatted_message,
                        reply_markup=keyboard,
                        parse_mode="Markdown",
                        disable_web_page_preview=True,
                    )
                else:
                    sent_message = await context.bot.send_message(
                        chat_id=chat_id,
                        text=formatted_message,
                        reply_markup=keyboard,
                        parse_mode="Markdown",
                        disable_web_page_preview=True,
                    )
                await self.db_manager.update_drop(
                    drop_id, {"bot_message_id": sent_message.message_id}
                )

            logger.info(
                f"Processed drop from user {user_id} in chat {chat_id}, topic {topic_id}"
            )

        except Exception as e:
            logger.error(f"Error in _process_drop: {e}")
            try:
                await message.reply_text("❌ Error processing your drop.", quote=True)
            except Exception:
                logger.exception("Failed to send error reply for drop processing")

    async def _process_signout(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, topic_id: int
    ) -> None:
        """Process a session signout."""
        try:
            message = update.effective_message
            if not message:
                return
            chat_id = message.chat_id
            user_id = message.from_user.id

            # Signout applies only during signout-active period after session ends
            active_session = await self.db_manager.get_signout_active_session_obj(
                chat_id
            )
            if not active_session:
                await message.reply_text(
                    "❌ No signout period is active.", quote=True
                )
                return

            # Resolve session id from possible types
            if hasattr(active_session, "id"):
                sid = active_session.id
            elif isinstance(active_session, dict):
                sid = active_session.get("id") or active_session.get("session_id")
            else:
                try:
                    sid = int(active_session)
                except Exception:
                    await message.reply_text(
                        "❌ Unable to determine session id.", quote=True
                    )
                    return

            # Record signout
            success = await self.session_service.record_signout(chat_id, user_id, sid)

            if success:
                await message.reply_text(
                    "✅ Successfully signed out from session.", quote=True
                )

                # Update reputation based on participation
                # This would be handled by reputation service

            else:
                await message.reply_text(
                    "❌ Error signing out. You may have already signed out.", quote=True
                )

        except Exception as e:
            logger.error(f"Error in _process_signout: {e}")
            await message.reply_text("❌ Error processing signout.", quote=True)

    async def handle_reaction(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle reaction updates for reaction counting."""
        try:
            # This would be called by a reaction handler
            # Telegram Bot API doesn't provide direct reaction updates
            # This is a placeholder for future implementation or webhook handling
            pass

        except Exception as e:
            logger.error(f"Error in handle_reaction: {e}")
