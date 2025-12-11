"""
Main entry point for the engagement bot.
Completely rebuilt and modularized system.
"""

import logging
import asyncio
import warnings
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters
from telegram.warnings import PTBUserWarning

# Import configuration from config.py (single source of truth)
from config import BOT_TOKEN, DATABASE_PATH, WEBHOOK_PORT, validate_config, ADMIN_IDS, ENABLE_PAYMENTS

# Import all handlers and services
from bot.database.db_manager import DatabaseManager
from bot.database.payment_config import PaymentConfigManager
from bot.handlers.admin_handlers import AdminHandlers
from bot.handlers.user_handlers import UserHandlers
from bot.handlers.message_handlers import MessageHandlers
from bot.handlers.ban_handlers import BanHandlers
from bot.handlers.callback_handlers import CallbackHandlers
from bot.handlers.session_handlers import SessionHandlers
from bot.handlers.topic_handlers import TopicHandlers
from bot.handlers.group_lifecycle_handlers import GroupLifecycleHandlers
from bot.handlers.payment_handlers import PaymentHandlers
from bot.handlers.payment_config_handlers import (
    PaymentConfigHandlers,
    GATEWAY_SELECT,
    HELEKET_API_KEY,
    HELEKET_SHOP_ID,
    HELEKET_TEST_MODE,
)
# Defaulter commands are implemented in modular handlers (BanHandlers)
# Defaulter commands are implemented in modular handlers (BanHandlers)


# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


# Suppress informational PTBUserWarning about mixing CallbackQueryHandler and MessageHandler
# (the library warns when per_message/per_user settings could affect callback tracking).
warnings.filterwarnings("ignore", category=PTBUserWarning, message=".*per_message.*")


class EngagementBot:
    """Main bot class that orchestrates all components."""

    def __init__(self, token: str, db_path: str = './data/bot.db'):
        self.token = token
        self.db_path = db_path
        self.application = None
        self.db_manager = None
        self.payment_config_manager = None
        self.handlers = {}

    async def initialize(self):
        """Initialize database and all handlers."""
        try:
            # Initialize database
            self.db_manager = DatabaseManager(self.db_path)
            await self.db_manager.init_db()
            logger.info("Database initialized successfully")

            # Initialize payment config manager
            self.payment_config_manager = PaymentConfigManager(self.db_path)
            await self.payment_config_manager.init_payment_config_table()
            logger.info("Payment configuration table initialized")

            # Initialize payment service
            from bot.payments.payment_service import PaymentService
            self.payment_service = PaymentService(self.db_manager, self.db_path)

            # Initialize core services used by handlers
            from bot.services.session_service import SessionService
            from bot.services.topic_service import TopicService
            self.session_service = SessionService(self.db_manager)
            self.topic_service = TopicService(self.db_manager)

            # Initialize all handlers
            self.handlers = {
                'admin': AdminHandlers(self.db_manager),
                'user': UserHandlers(self.db_manager),
                'message': MessageHandlers(self.db_manager),
                'ban': BanHandlers(self.db_manager, self.db_path),
                'callback': CallbackHandlers(self.db_manager, self.payment_service, self.db_path),
                'session': SessionHandlers(self.db_manager, self.session_service, self.topic_service, ADMIN_IDS),
                'topic': TopicHandlers(self.db_manager),
                'group_lifecycle': GroupLifecycleHandlers(self.db_manager),
                'payment': PaymentHandlers(self.payment_service),
                'payment_config': PaymentConfigHandlers(self.db_path)
            }

            logger.info("All handlers initialized successfully")

        except Exception as e:
            logger.error(f"Error during initialization: {e}")
            raise

    def setup_handlers(self):
        """Setup all command and message handlers."""
        try:
            # Create application
            self.application = Application.builder().token(self.token).build()

            # Payment gateway configuration (superadmin-only via DM)
            conv_setupgateway = ConversationHandler(
                entry_points=[
                    CommandHandler(
                        "setupgateway",
                        self.handlers['payment_config'].setup_payment_gateway,
                        filters=filters.ChatType.PRIVATE,
                    )
                ],
                states={
                    GATEWAY_SELECT: [
                        CallbackQueryHandler(
                            self.handlers['payment_config'].gateway_selected,
                            pattern=r"^(setup_heleket|cancel_setup)$",
                        )
                    ],
                    HELEKET_API_KEY: [
                        MessageHandler(
                            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
                            self.handlers['payment_config'].heleket_api_key,
                        )
                    ],
                    HELEKET_SHOP_ID: [
                        MessageHandler(
                            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
                            self.handlers['payment_config'].heleket_shop_id,
                        )
                    ],
                    HELEKET_TEST_MODE: [
                        CallbackQueryHandler(
                            self.handlers['payment_config'].heleket_test_mode,
                            pattern=r"^(test_mode_yes|test_mode_no)$",
                        )
                    ],
                },
                fallbacks=[
                    CommandHandler(
                        "cancel",
                        self.handlers['payment_config'].cancel_setup,
                        filters=filters.ChatType.PRIVATE,
                    )
                ],
                per_message=True,
            )
            self.application.add_handler(conv_setupgateway)

            self.application.add_handler(CommandHandler("viewgateways", self.handlers['payment_config'].view_gateways, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("togglegateway", self.handlers['payment_config'].toggle_gateway, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("deletegateway", self.handlers['payment_config'].delete_gateway, filters=filters.ChatType.PRIVATE))

            async def route_balance(update, context):
                try:
                    await self.handlers['user'].handle_balance(update, context)
                except Exception:
                    pass
            self.application.add_handler(CommandHandler("balance", route_balance, filters=filters.ChatType.PRIVATE))

            # Admin commands
            self.application.add_handler(CommandHandler("admin", self.handlers['admin'].admin_menu, filters=filters.ChatType.PRIVATE))
            # Backwards-compatible alias from monolith: adminmenu
            self.application.add_handler(CommandHandler("adminmenu", self.handlers['admin'].admin_menu, filters=filters.ChatType.PRIVATE))
            # Admin commands overview
            self.application.add_handler(CommandHandler("admincommands", self.handlers['admin'].handle_admin_commands, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("adminmanual", self.handlers['admin'].adminmanual_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("superadminmanual", self.handlers['admin'].superadminmanual_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("creatormanual", self.handlers['admin'].creatormanual_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("setfreegroup", self.handlers['admin'].set_free_group_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("adduserbalance", self.handlers['admin'].add_user_balance_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("addgroupbalance", self.handlers['admin'].add_group_balance_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("approvegroup", self.handlers['admin'].approve_group_cmd))
            self.application.add_handler(CommandHandler("topics", self.handlers['admin'].handle_topics_command, filters=filters.ChatType.GROUPS))
            self.application.add_handler(CommandHandler("settopicmode", self.handlers['admin'].set_topic_mode))
            # Admin summary/export/droplist commands (monolith compatibility)
            self.application.add_handler(CommandHandler("summary", self.handlers['admin'].handle_summary))
            self.application.add_handler(CommandHandler("getdroplist", self.handlers['admin'].handle_getdroplist))
            self.application.add_handler(CommandHandler("export", self.handlers['admin'].handle_export))
            self.application.add_handler(CommandHandler("clearsession", self.handlers['admin'].handle_clearsession))
            self.application.add_handler(CommandHandler("setreminder", self.handlers['admin'].set_reminder))
            self.application.add_handler(CommandHandler("setlinkscount", self.handlers['topic'].set_links_count))
            # Topic approval commands removed: topics are auto-approved when mode/signout is set
            # XID change approval commands
            self.application.add_handler(CommandHandler("viewpending", self.handlers['admin'].viewpending_cmd))
            self.application.add_handler(CommandHandler("approve", self.handlers['admin'].approve_cmd))
            self.application.add_handler(CommandHandler("unapprove", self.handlers['admin'].unapprove_cmd))
            # Group permission controls
            self.application.add_handler(CommandHandler("sr", self.handlers['admin'].sr_cmd))
            self.application.add_handler(CommandHandler("er", self.handlers['admin'].er_cmd))
            # Reputation management
            self.application.add_handler(CommandHandler("userpoint", self.handlers['admin'].userpoint_cmd))
            self.application.add_handler(CommandHandler("addpoints", self.handlers['admin'].addpoints_cmd))
            self.application.add_handler(CommandHandler("audit", self.handlers['admin'].audit_cmd))
            self.application.add_handler(CommandHandler("sessionhistory", self.handlers['admin'].session_history_cmd))
            self.application.add_handler(CommandHandler("setfine", self.handlers['admin'].set_fine_amount))
            self.application.add_handler(CommandHandler("setdroppayment", self.handlers['admin'].set_drop_payment))
            self.application.add_handler(CommandHandler("setmutefine", self.handlers['admin'].set_mute_fine_amount))
            self.application.add_handler(CommandHandler("setmaxdrops", self.handlers['admin'].set_max_drops))
            self.application.add_handler(CommandHandler("pendingpayments", self.handlers['admin'].pending_payments, filters=filters.ChatType.PRIVATE))
            # Admin payments: balance (alias), payout
            self.application.add_handler(CommandHandler("adminbalance", self.handlers['admin'].balance_cmd, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("requestpayout", self.handlers['admin'].request_payout_cmd))
            self.application.add_handler(CommandHandler("checkpayout", self.handlers['admin'].check_payout_cmd))
            self.application.add_handler(CommandHandler("approvepayout", self.handlers['admin'].approve_payout_cmd))
            self.application.add_handler(CommandHandler("setfinanceadmin", self.handlers['admin'].set_finance_admin_cmd))
            # Admin stats
            self.application.add_handler(CommandHandler("stats", self.handlers['admin'].stats_cmd))
            # Creator/support configuration
            self.application.add_handler(CommandHandler("set_support_username", self.handlers['admin'].set_support_username_cmd, filters=filters.ChatType.PRIVATE))
            # Scam review
            self.application.add_handler(CommandHandler("scam", self.handlers['admin'].scam_cmd))
            # Giveaway
            self.application.add_handler(CommandHandler("giveaway", self.handlers['admin'].giveaway_cmd))

            self.application.add_handler(CommandHandler("prunereactions", self.handlers['admin'].prunereactions_cmd))

            # User commands
            self.application.add_handler(CommandHandler("start", self.handlers['user'].handle_start))
            self.application.add_handler(CommandHandler("help", self.handlers['user'].handle_help))
            # Monolith alias: /getgroupid
            self.application.add_handler(CommandHandler("getgroupid", self.handlers['user'].handle_getgroupid))
            # Admin user lookup (monolith had /getid)
            self.application.add_handler(CommandHandler("getid", self.handlers['admin'].handle_getid))
            self.application.add_handler(CommandHandler("points", self.handlers['user'].handle_points))
            self.application.add_handler(CommandHandler("drops", self.handlers['user'].handle_drops))

            self.application.add_handler(CommandHandler("myxid", self.handlers['user'].handle_myxid))
            self.application.add_handler(CommandHandler("leaderboard", self.handlers['user'].handle_leaderboard))
            self.application.add_handler(CommandHandler("changexid", self.handlers['user'].handle_changexid))
            self.application.add_handler(CommandHandler("manual", self.handlers['user'].handle_manual))
            self.application.add_handler(CommandHandler("rules", self.handlers['user'].handle_rules))
            # User commands overview
            self.application.add_handler(CommandHandler("commands", self.handlers['user'].handle_commands))
            # Support system
            self.application.add_handler(CommandHandler("support", self.handlers['user'].handle_support))
            self.application.add_handler(CommandHandler("custombot", self.handlers['user'].handle_custombot, filters=filters.ChatType.PRIVATE))

            # Session commands
            #self.application.add_handler(CommandHandler("startsession", self.handlers['session'].start_session))
            #self.application.add_handler(CommandHandler("endsession", self.handlers['session'].end_session))
            self.application.add_handler(CommandHandler("defaulters", self.handlers['session'].get_defaulters))
            self.application.add_handler(CommandHandler("sessionstats", self.handlers['session'].get_session_stats))

            # Topic commands
            self.application.add_handler(CommandHandler("setsignout", self.handlers['topic'].set_signout_topic))
            self.application.add_handler(CommandHandler("removetopicmode", self.handlers['topic'].remove_topic_mode))
            # Signout controls (start/stop signout period)
            self.application.add_handler(CommandHandler("signout", self.handlers['session'].cmd_signout))
            self.application.add_handler(CommandHandler("stopsignout", self.handlers['session'].cmd_stopsignout))
            # Defaulter management
            self.application.add_handler(CommandHandler("warndefaulters", self.handlers['ban'].warndefaulters_cmd))

            # Defaulter commands implemented in BanHandlers (admin-only)
            self.application.add_handler(CommandHandler("mutedefaulters", self.handlers['ban'].mutedefaulters_cmd))
            self.application.add_handler(CommandHandler("bandefaulters", self.handlers['ban'].bandefaulters_cmd))
            # Warning system
            self.application.add_handler(CommandHandler("warn", self.handlers['admin'].warn_cmd))
            self.application.add_handler(CommandHandler("removewarn", self.handlers['admin'].removewarn_cmd))

            # Ban commands
            self.application.add_handler(CommandHandler("ban", self.handlers['ban'].ban_user))
            self.application.add_handler(CommandHandler("unban", self.handlers['ban'].unban_user))
            # Mute commands (temporary restriction)
            self.application.add_handler(CommandHandler("mute", self.handlers['ban'].mute_user))
            self.application.add_handler(CommandHandler("unmute", self.handlers['ban'].unmute_user))
            self.application.add_handler(CommandHandler("appeal", self.handlers['ban'].handle_ban_appeal))

            # Payment commands (DM-only)
            self.application.add_handler(CommandHandler("buydrop", self.handlers['payment'].buy_drop_permission, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("checkpayment", self.handlers['payment'].check_payment_status, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("payfine", self.handlers['payment'].cmd_pay_fine, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("payunmute", self.handlers['payment'].cmd_pay_unmute, filters=filters.ChatType.PRIVATE))
            self.application.add_handler(CommandHandler("pay", self.handlers['payment'].cmd_pay, filters=filters.ChatType.PRIVATE))

            # Message handlers
            # Admin DM text flows
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, self.handlers['admin'].handle_admin_text_input))
            # Payment amount/link entry (DM only)
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, self.handlers['payment'].handle_payment_text_input))
            # User DM intake flows
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, self.handlers['user'].handle_user_text_input))
            # Inline warning removal callback (admin-only)
            self.application.add_handler(CallbackQueryHandler(self.handlers['admin'].removewarn_callback, pattern=r"^removewarn:\d+$"))
            # Payment-specific callbacks (route early)
            # Include 'payment:' so add-funds flow is handled by PaymentHandlers (amount prompt)
            self.application.add_handler(CallbackQueryHandler(self.handlers['payment'].handle_payment_callback, pattern=r"^(pay:|check_payment_|get_payment_link_|cancel_payment_|user_balance|ub:)"))
            # General callback handler (fallback)
            self.application.add_handler(CallbackQueryHandler(self.handlers['callback'].handle_callback))
            # Text message handler
            self.application.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, self.handlers['message'].handle_message))

            # Bot lifecycle: added to group
            from telegram.ext import ChatMemberHandler
            self.application.add_handler(ChatMemberHandler(self.handlers['group_lifecycle'].on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

            try:
                async def subscription_job(context):
                    try:
                        from datetime import datetime, timezone, timedelta
                        fee = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
                        admin_ids = getattr(__import__('config'), 'ADMIN_IDS', [])
                        groups = await self.db_manager.get_all_groups()
                        if not groups:
                            return
                        for aid in admin_ids:
                            now = datetime.now(timezone.utc)
                            last_key = f"sub_last_{aid}"
                            last_val = await self.db_manager.get_config_value(last_key)
                            notify_key = f"sub_notify_last_{aid}"
                            notify_val = await self.db_manager.get_config_value(notify_key)
                            def same_day(ts):
                                try:
                                    dt = datetime.fromisoformat(ts)
                                    return dt.date() == now.date()
                                except Exception:
                                    return False
                            bal = await self.db_manager.get_admin_balance(aid)

                            # First-time trial: 7 days
                            if not last_val:
                                trial_key = f"sub_trial_start_{aid}"
                                trial_val = await self.db_manager.get_config_value(trial_key)
                                if not trial_val:
                                    await self.db_manager.set_config_value(trial_key, now.isoformat())
                                    trial_val = now.isoformat()
                                try:
                                    trial_dt = datetime.fromisoformat(trial_val)
                                except Exception:
                                    trial_dt = now
                                days_used = max(0, (now - trial_dt).days)
                                days_left = max(0, 7 - days_used)
                                if not same_day(notify_val):
                                    try:
                                        await self.db_manager.set_config_value(notify_key, now.isoformat())
                                    except Exception:
                                        pass
                                    try:
                                        await context.bot.send_message(
                                            chat_id=aid,
                                            text=f"🎁 Trial active. {days_left} day(s) left. Add funds to continue after trial.")
                                    except Exception:
                                        pass
                                continue

                            # Normal renewal flow
                            try:
                                last_dt = datetime.fromisoformat(last_val)
                                due = (now - last_dt) >= timedelta(days=30)
                            except Exception:
                                due = True
                            if not due:
                                continue
                            if bal >= fee:
                                await self.db_manager.update_admin_balance(aid, -fee, reason="subscription_fee", metadata="monthly")
                                await self.db_manager.set_config_value(last_key, now.isoformat())
                                try:
                                    await context.bot.send_message(chat_id=aid, text=f"✅ Subscription renewed. ${fee:.2f} deducted from your balance.")
                                except Exception:
                                    pass
                            else:
                                grace_key = f"sub_grace_start_{aid}"
                                grace_val = await self.db_manager.get_config_value(grace_key)
                                if not grace_val:
                                    await self.db_manager.set_config_value(grace_key, now.isoformat())
                                    grace_val = now.isoformat()
                                try:
                                    grace_dt = datetime.fromisoformat(grace_val)
                                except Exception:
                                    grace_dt = now
                                grace_used = max(0, (now - grace_dt).days)
                                days_left = max(0, 7 - grace_used)
                                if not same_day(notify_val):
                                    try:
                                        await self.db_manager.set_config_value(notify_key, now.isoformat())
                                    except Exception:
                                        pass
                                    try:
                                        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                                        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ Add Funds", callback_data="payment:add_funds")]])
                                        await context.bot.send_message(chat_id=aid, text=f"⚠️ Your balance is low. Please add funds within {days_left} day(s) to renew your subscription.", reply_markup=kb)
                                    except Exception:
                                        pass
                    except Exception:
                        pass
                self.application.job_queue.run_repeating(subscription_job, interval=86400, first=10)
            except Exception:
                pass

            try:
                async def group_subscription_job(context):
                    try:
                        from datetime import datetime, timezone, timedelta
                        groups = await self.db_manager.get_all_groups()
                        if not groups:
                            return
                        now = datetime.now(timezone.utc)
                        for g in groups:
                            gid = int(g.get('chat_id'))
                            title = g.get('title') or str(gid)
                            info = await self.db_manager.get_group_subscription_info(gid)
                            if not info:
                                continue
                            status = (info.get('status') or '').lower()
                            notify_key = f"group_sub_notify_last_{gid}"
                            notify_val = await self.db_manager.get_config_value(notify_key)
                            def same_day(ts):
                                try:
                                    dt = datetime.fromisoformat(ts)
                                    return dt.date() == now.date()
                                except Exception:
                                    return False
                            days_left = None
                            if status == 'trial' and info.get('trial_started_at'):
                                try:
                                    ts = datetime.fromisoformat(info['trial_started_at'])
                                except Exception:
                                    ts = now
                                used = max(0, (now - ts).days)
                                days_left = max(0, 7 - used)
                                if days_left is not None and not same_day(notify_val):
                                    try:
                                        await self.db_manager.set_config_value(notify_key, now.isoformat())
                                    except Exception:
                                        pass
                                    try:
                                        fa = await self.db_manager.get_group_finance_admin(gid)
                                    except Exception:
                                        fa = None
                                    recipients = []
                                    if fa:
                                        recipients.append(int(fa))
                                    try:
                                        reg = await self.db_manager.get_group_registrar(gid)
                                        if reg:
                                            recipients.append(int(reg))
                                    except Exception:
                                        pass
                                    if not recipients:
                                        recipients = getattr(__import__('config'), 'ADMIN_IDS', []) or []
                                    for rid in recipients:
                                        try:
                                            await context.bot.send_message(chat_id=int(rid), text=f"🎁 Trial active for {title}. {days_left} day(s) left.")
                                        except Exception:
                                            pass
                            elif status != 'active':
                                # Trial ended and not active
                                try:
                                    fa = await self.db_manager.get_group_finance_admin(gid)
                                except Exception:
                                    fa = None
                                recipients = []
                                if fa:
                                    recipients.append(int(fa))
                                try:
                                    reg = await self.db_manager.get_group_registrar(gid)
                                    if reg:
                                        recipients.append(int(reg))
                                except Exception:
                                    pass
                                if not recipients:
                                    recipients = getattr(__import__('config'), 'ADMIN_IDS', []) or []
                                if not same_day(notify_val):
                                    try:
                                        await self.db_manager.set_config_value(notify_key, now.isoformat())
                                    except Exception:
                                        pass
                                    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                                    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🪪 Subscribe Group", callback_data="pay:choosegroup:subscribe")]])
                                    for rid in recipients:
                                        try:
                                            await context.bot.send_message(chat_id=int(rid), text=f"⛔ Trial ended for {title}. Subscribe to continue.", reply_markup=kb)
                                        except Exception:
                                            pass
                    except Exception:
                        pass
                self.application.job_queue.run_repeating(group_subscription_job, interval=86400, first=20)
            except Exception:
                pass

            # Poll Heleket payments if webhook is not available
            try:
                async def payment_poll_job(context):
                    try:
                        import aiosqlite
                        # Fetch pending Heleket payments
                        rows = []
                        async with aiosqlite.connect(self.db_manager.db_path) as db:
                            db.row_factory = aiosqlite.Row
                            async with db.execute(
                                """
                                SELECT id, user_id, invoice_id, gateway, purpose
                                FROM payments
                                WHERE status='pending' AND gateway='heleket'
                                ORDER BY created_at ASC
                                LIMIT 50
                                """
                            ) as cur:
                                rows = await cur.fetchall()

                        for row in rows:
                            invoice_id = row["invoice_id"] or str(row["id"]) if row["id"] is not None else None
                            if not invoice_id:
                                continue
                            result = await self.payment_service.check_payment_status(invoice_id)
                            status = result.get("status", "pending")
                            # On completion, process business logic and notify user
                            if status == "completed":
                                await self.payment_service.process_payment_completion(invoice_id)
                                try:
                                    msg = "✅ Payment confirmed. Your purchase has been processed."
                                    try:
                                        purpose = str(row.get("purpose") or "")
                                    except Exception:
                                        purpose = ""
                                    if purpose == "drop_permission":
                                        msg = (
                                            "✅ Payment confirmed.\n\n"
                                            "Reply to this message with your X/Twitter link. If a session is not active in the selected group, it will be queued and posted automatically when the session starts."
                                        )
                                    elif purpose == "group_subscription":
                                        msg = "✅ Subscription activated for the selected group."
                                    await context.bot.send_message(chat_id=int(row["user_id"]), text=msg)
                                    if purpose == "custom_bot_fee":
                                        try:
                                            creator_id = getattr(__import__('config'), "CREATOR_ID", 0)
                                            if creator_id:
                                                req = await self.db_manager.get_latest_custom_bot_request(int(row["user_id"]))
                                                if req:
                                                    usernames = req.get("superadmin_usernames") or req.get("superadmin_ids") or ""
                                                    ids = req.get("superadmin_ids_resolved") or req.get("superadmin_ids") or ""
                                                    txt = (
                                                        "🆕 Custom Bot Paid\n\n"
                                                        f"User: {row['user_id']}\n"
                                                        f"Name: {req.get('bot_name')}\n"
                                                        f"Superadmin Usernames: {usernames}\n"
                                                        f"Superadmin IDs: {ids}\n"
                                                    )
                                                    await context.bot.send_message(chat_id=int(creator_id), text=txt)
                                        except Exception:
                                            pass
                                except Exception:
                                    pass
                            elif status in {"failed", "expired"}:
                                # Status already updated by check_payment; inform user
                                try:
                                    await context.bot.send_message(
                                        chat_id=int(row["user_id"]),
                                        text=f"❌ Payment {status}. If money was deducted, please contact support.",
                                    )
                                except Exception:
                                    pass
                    except Exception:
                        # Avoid crashing the job loop on transient errors
                        pass

                # Run polling every 30 seconds, start after initial delay
                self.application.job_queue.run_repeating(payment_poll_job, interval=30, first=15)
            except Exception:
                pass

            try:
                async def prune_job(context):
                    try:
                        groups = await self.db_manager.get_all_groups()
                        for g in groups:
                            gid = int(g.get("chat_id") or 0)
                            if gid:
                                await self.db_manager.prune_reactions_history(gid)
                    except Exception:
                        pass
                self.application.job_queue.run_repeating(prune_job, interval=86400, first=120)
            except Exception:
                pass

            logger.info("All handlers registered successfully")

        except Exception as e:
            logger.error(f"Error setting up handlers: {e}")
            raise

    async def start_polling(self):
        """Start the bot with polling."""
        try:
            await self.initialize()
            self.setup_handlers()

            logger.info("Starting bot polling...")
            await self.application.run_polling(
                allowed_updates=['message', 'callback_query', 'chat_member', 'my_chat_member']
            )

        except Exception as e:
            logger.error(f"Error starting bot: {e}")
            raise

    async def start_webhook(self, webhook_url: str, port: int = 8443):
        """Start the bot with webhook (for production)."""
        try:
            await self.initialize()
            self.setup_handlers()

            logger.info(f"Starting bot webhook on {webhook_url}:{port}")
            await self.application.run_webhook(
                listen="0.0.0.0",
                port=port,
                webhook_url=webhook_url,
                allowed_updates=['message', 'callback_query', 'chat_member', 'my_chat_member']
            )

        except Exception as e:
            logger.error(f"Error starting webhook: {e}")
            raise


def run():
    """Run the bot with explicit event loop management.

    This avoids nested use of `asyncio.run` which can cause "Cannot close a running
    event loop" errors when the telegram `Application` lifecycle also manages the
    loop. We create a dedicated loop, run async initialization on it, then run
    `Application.run_polling` on the same loop using `run_until_complete`.
    """
    try:
        # Validate configuration before starting
        validate_config()
        logger.info("Configuration validated successfully")

    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        logger.error("Please check your .env file and ensure all required variables are set")
        return

    # Create data directory if it doesn't exist
    import os
    db_dir = os.path.dirname(DATABASE_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)

    # Create bot instance
    bot = EngagementBot(BOT_TOKEN, DATABASE_PATH)

    # Create and set a new event loop for the application lifecycle
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        # Run async initialization (db init, payment config, handlers setup)
        loop.run_until_complete(bot.initialize())
        bot.setup_handlers()

        # Start aiohttp webhook server in background thread if payments enabled
        try:
            if ENABLE_PAYMENTS:
                from aiohttp import web
                from bot.server.webhook_server import create_webhook_app

                def _start_web_server(app):
                    web.run_app(app, host="0.0.0.0", port=WEBHOOK_PORT, handle_signals=False)
                app = create_webhook_app(bot.payment_service)
                import threading
                t = threading.Thread(target=_start_web_server, args=(app,), daemon=True)
                t.start()
                logger.info(f"Payment webhook server started on port {WEBHOOK_PORT}")
        except Exception as e:
            logger.error(f"Failed to start payment webhook server: {e}")

        logger.info("Starting bot polling...")
        # Call the synchronous convenience method which manages its own loop.
        # This avoids nested loop management issues.
        bot.application.run_polling(
            allowed_updates=['message', 'callback_query', 'chat_member', 'my_chat_member']
        )

    except KeyboardInterrupt:
        logger.info("Bot stopped by user")

    except Exception as e:
        logger.error(f"Fatal error: {e}")

    finally:
        try:
            loop.close()
        except Exception:
            pass


if __name__ == '__main__':
    run()
