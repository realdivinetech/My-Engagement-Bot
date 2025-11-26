"""
Main entry point for the engagement bot.
Completely rebuilt and modularized system.
"""

import logging
import asyncio
from typing import Dict, Any
import warnings
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ConversationHandler
from telegram.warnings import PTBUserWarning

# Import configuration from config.py (single source of truth)
from config import BOT_TOKEN, DATABASE_PATH, WEBHOOK_URL, WEBHOOK_PORT, validate_config, ADMIN_IDS, ENABLE_PAYMENTS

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
from bot.handlers.payment_config_handlers import PaymentConfigHandlers
from bot.handlers.payment_config_handlers import (
    GATEWAY_SELECT, CRYPTOMUS_API_KEY, CRYPTOMUS_MERCHANT_ID, CRYPTOMUS_TEST_MODE,
    HELEKET_API_KEY, HELEKET_SHOP_ID, HELEKET_TEST_MODE
)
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
            
            # Payment Gateway Configuration Conversation Handler
            payment_config_conv = ConversationHandler(
                entry_points=[CommandHandler("setupgateway", self.handlers['payment_config'].setup_payment_gateway)],
                states={
                    GATEWAY_SELECT: [CallbackQueryHandler(self.handlers['payment_config'].gateway_selected)],
                    CRYPTOMUS_API_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handlers['payment_config'].cryptomus_api_key)],
                    CRYPTOMUS_MERCHANT_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handlers['payment_config'].cryptomus_merchant_id)],
                    CRYPTOMUS_TEST_MODE: [CallbackQueryHandler(self.handlers['payment_config'].cryptomus_test_mode)],
                    HELEKET_API_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handlers['payment_config'].heleket_api_key)],
                    HELEKET_SHOP_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handlers['payment_config'].heleket_shop_id)],
                    HELEKET_TEST_MODE: [CallbackQueryHandler(self.handlers['payment_config'].heleket_test_mode)],
                },
                fallbacks=[CommandHandler("cancel", self.handlers['payment_config'].cancel_setup)],
                per_user=True
            )
            self.application.add_handler(payment_config_conv)
            
            # Payment Gateway Management Commands
            self.application.add_handler(CommandHandler("viewgateways", self.handlers['payment_config'].view_gateways))
            self.application.add_handler(CommandHandler("togglegateway", self.handlers['payment_config'].toggle_gateway))
            self.application.add_handler(CommandHandler("deletegateway", self.handlers['payment_config'].delete_gateway))
            
            # Admin commands
            self.application.add_handler(CommandHandler("admin", self.handlers['admin'].admin_menu))
            # Backwards-compatible alias from monolith: adminmenu
            self.application.add_handler(CommandHandler("adminmenu", self.handlers['admin'].admin_menu))
            # Admin commands overview
            self.application.add_handler(CommandHandler("admincommands", self.handlers['admin'].handle_admin_commands))
            self.application.add_handler(CommandHandler("approvegroup", self.handlers['admin'].approve_group_cmd))
            self.application.add_handler(CommandHandler("topics", self.handlers['admin'].handle_topics_command))
            self.application.add_handler(CommandHandler("settopicmode", self.handlers['admin'].set_topic_mode))
            # Admin summary/export/droplist commands (monolith compatibility)
            self.application.add_handler(CommandHandler("summary", self.handlers['admin'].handle_summary))
            self.application.add_handler(CommandHandler("getdroplist", self.handlers['admin'].handle_getdroplist))
            self.application.add_handler(CommandHandler("export", self.handlers['admin'].handle_export))
            self.application.add_handler(CommandHandler("clearsession", self.handlers['admin'].handle_clearsession))
            self.application.add_handler(CommandHandler("setreminder", self.handlers['admin'].set_reminder))
            self.application.add_handler(CommandHandler("setlinkscount", self.handlers['topic'].set_links_count))
            # Topic approval commands (renamed to avoid conflict with XID approval)
            self.application.add_handler(CommandHandler("approvetopic", self.handlers['admin'].approve_topic_cmd))
            self.application.add_handler(CommandHandler("unapprovetopic", self.handlers['admin'].unapprove_topic_cmd))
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
            self.application.add_handler(CommandHandler("setmaxdrops", self.handlers['admin'].set_max_drops))
            self.application.add_handler(CommandHandler("pendingpayments", self.handlers['admin'].pending_payments))
            self.application.add_handler(CommandHandler("paymentsettings", self.handlers['admin'].payment_settings))
            self.application.add_handler(CommandHandler("paymentsetting", self.handlers['admin'].payment_settings))
            # Admin stats
            self.application.add_handler(CommandHandler("stats", self.handlers['admin'].stats_cmd))
            
            # User commands
            self.application.add_handler(CommandHandler("start", self.handlers['user'].handle_start))
            self.application.add_handler(CommandHandler("help", self.handlers['user'].handle_help))
            # Monolith alias: /getgroupid
            self.application.add_handler(CommandHandler("getgroupid", self.handlers['user'].handle_getgroupid))
            # Admin user lookup (monolith had /getid)
            self.application.add_handler(CommandHandler("getid", self.handlers['admin'].handle_getid))
            self.application.add_handler(CommandHandler("points", self.handlers['user'].handle_points))
            self.application.add_handler(CommandHandler("drops", self.handlers['user'].handle_drops))
            self.application.add_handler(CommandHandler("xid", self.handlers['user'].handle_xid))
            self.application.add_handler(CommandHandler("myxid", self.handlers['user'].handle_myxid))
            self.application.add_handler(CommandHandler("leaderboard", self.handlers['user'].handle_leaderboard))
            self.application.add_handler(CommandHandler("changexid", self.handlers['user'].handle_xid))
            self.application.add_handler(CommandHandler("manual", self.handlers['user'].handle_manual))
            self.application.add_handler(CommandHandler("rules", self.handlers['user'].handle_rules))
            # User commands overview
            self.application.add_handler(CommandHandler("commands", self.handlers['user'].handle_commands))
            # Support system
            self.application.add_handler(CommandHandler("support", self.handlers['user'].handle_support))
            self.application.add_handler(CommandHandler("setsupport", self.handlers['admin'].setsupport_cmd))
            
            # Session commands
            self.application.add_handler(CommandHandler("startsession", self.handlers['session'].start_session))
            self.application.add_handler(CommandHandler("endsession", self.handlers['session'].end_session))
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
            
            # Payment commands
            self.application.add_handler(CommandHandler("buydrop", self.handlers['payment'].buy_drop_permission))
            self.application.add_handler(CommandHandler("checkpayment", self.handlers['payment'].check_payment_status))
            
            # Message handlers
            # Admin DM text flows (ban days / autocheck)
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, self.handlers['admin'].handle_admin_text_input))
            # Inline warning removal callback (admin-only)
            self.application.add_handler(CallbackQueryHandler(self.handlers['admin'].removewarn_callback, pattern=r"^removewarn:\d+$"))
            # General callback handler (fallback)
            self.application.add_handler(CallbackQueryHandler(self.handlers['callback'].handle_callback))
            # Text message handler
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handlers['message'].handle_message))

            # Bot lifecycle: added to group
            from telegram.ext import ChatMemberHandler
            self.application.add_handler(ChatMemberHandler(self.handlers['group_lifecycle'].on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
            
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
