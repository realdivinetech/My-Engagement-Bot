"""
Payment configuration handlers for admins.
Allows admins to configure payment gateways through bot commands.
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from ..database.payment_config import PaymentConfigManager
from ..utils.admin_check import admin_only
import config

logger = logging.getLogger(__name__)

# Conversation states
(GATEWAY_SELECT, CRYPTOMUS_API_KEY, CRYPTOMUS_MERCHANT_ID, CRYPTOMUS_TEST_MODE,
 HELEKET_API_KEY, HELEKET_SHOP_ID, HELEKET_TEST_MODE, CONFIRM_CONFIG) = range(8)


class PaymentConfigHandlers:
    """Handles payment gateway configuration commands."""
    
    def __init__(self, db_file: str):
        self.config_manager = PaymentConfigManager(db_file)
    
    async def setup_payment_gateway(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Start payment gateway setup conversation."""
        try:
            if not await admin_only(update, context):
                return ConversationHandler.END
            
            keyboard = [
                [InlineKeyboardButton("💎 Cryptomus", callback_data="setup_cryptomus")],
                [InlineKeyboardButton("💳 Heleket", callback_data="setup_heleket")],
                [InlineKeyboardButton("❌ Cancel", callback_data="cancel_setup")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            message = """
🔧 **Payment Gateway Setup**

Select which payment gateway you want to configure:

**Cryptomus** - Cryptocurrency payment processor
**Heleket** - Multi-currency payment gateway

You'll need to provide API credentials from your gateway account.

Sign up links (copy your API key from dashboard):
• Cryptomus: https://app.cryptomus.com/signup/?ref=7YpR3P
• Heleket: https://dash.heleket.com/signup?ref=0joDp6

Note: In many cases, KYC may not be required to obtain an API key.
            """
            
            await update.message.reply_text(
                message,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
            return GATEWAY_SELECT
        
        except Exception as e:
            logger.error(f"Error in setup_payment_gateway: {e}")
            await update.message.reply_text("❌ Error starting gateway setup.")
            return ConversationHandler.END
    
    async def gateway_selected(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle gateway selection."""
        query = update.callback_query
        await query.answer()
        
        if query.data == "cancel_setup":
            await query.edit_message_text("❌ Gateway setup cancelled.")
            return ConversationHandler.END
        
        if query.data == "setup_cryptomus":
            context.user_data['gateway'] = 'cryptomus'
            await query.edit_message_text(
                "💎 **Cryptomus Setup**\n\n"
                "Sign up: https://app.cryptomus.com/signup/?ref=7YpR3P\n"
                "Copy your **API Key** from the Cryptomus dashboard (API settings), then paste it here.\n\n"
                "Send /cancel to abort setup.",
                parse_mode='Markdown'
            )
            return CRYPTOMUS_API_KEY
        
        elif query.data == "setup_heleket":
            context.user_data['gateway'] = 'heleket'
            await query.edit_message_text(
                "💳 **Heleket Setup**\n\n"
                "Sign up: https://dash.heleket.com/signup?ref=0joDp6\n"
                "Copy your **API Key** from the Heleket dashboard (API settings), then paste it here.\n\n"
                "Send /cancel to abort setup.",
                parse_mode='Markdown'
            )
            return HELEKET_API_KEY
        
        return ConversationHandler.END
    
    async def cryptomus_api_key(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Cryptomus API key input."""
        api_key = update.message.text.strip()
        
        if not api_key or len(api_key) < 10:
            await update.message.reply_text(
                "❌ Invalid API key. Please enter a valid Cryptomus API key:"
            )
            return CRYPTOMUS_API_KEY
        
        context.user_data['cryptomus_api_key'] = api_key
        
        await update.message.reply_text(
            "✅ API Key saved.\n\n"
            "Now please enter your **Cryptomus Merchant ID**:",
            parse_mode='Markdown'
        )
        
        return CRYPTOMUS_MERCHANT_ID
    
    async def cryptomus_merchant_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Cryptomus merchant ID input."""
        merchant_id = update.message.text.strip()
        
        if not merchant_id:
            await update.message.reply_text(
                "❌ Invalid Merchant ID. Please enter a valid Cryptomus Merchant ID:"
            )
            return CRYPTOMUS_MERCHANT_ID
        
        context.user_data['cryptomus_merchant_id'] = merchant_id
        
        keyboard = [
            [InlineKeyboardButton("✅ Test Mode (Recommended)", callback_data="test_mode_yes")],
            [InlineKeyboardButton("🔴 Live Mode", callback_data="test_mode_no")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "✅ Merchant ID saved.\n\n"
            "**Select mode:**\n"
            "• Test Mode - For testing (no real transactions)\n"
            "• Live Mode - Real transactions with real money\n\n"
            "⚠️ Use Test Mode first to verify everything works!",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
        
        return CRYPTOMUS_TEST_MODE
    
    async def cryptomus_test_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Cryptomus test mode selection."""
        query = update.callback_query
        await query.answer()
        
        test_mode = query.data == "test_mode_yes"
        context.user_data['test_mode'] = test_mode
        
        # Compute callback URL tied to group id (unique per group)
        try:
            chat = update.effective_chat
            group_id = chat.id if chat and chat.type in ['group', 'supergroup'] else context.user_data.get('target_group')
        except Exception:
            group_id = None
        try:
            import config
            base = getattr(config, 'WEBHOOK_URL', '') or ''
            if base:
                callback_url = f"{base.rstrip('/')}/payments/cryptomus/{group_id or 'global'}"
            else:
                callback_url = f"https://your-domain.example/engagement-bot/payments/cryptomus/{group_id or 'global'}"
        except Exception:
            callback_url = f"https://your-domain.example/engagement-bot/payments/cryptomus/{group_id or 'global'}"

        # Save configuration
        config_data = {
            'api_key': context.user_data['cryptomus_api_key'],
            'merchant_id': context.user_data['cryptomus_merchant_id'],
            'test_mode': test_mode,
            'enabled': True,
            'metadata': {
                'callback_url': callback_url,
                'group_id': group_id
            }
        }
        
        success = await self.config_manager.set_gateway_config(
            'cryptomus',
            config_data,
            update.effective_user.id
        )
        
        if success:
            mode_text = "Test Mode" if test_mode else "Live Mode"
            await query.edit_message_text(
                f"✅ **Cryptomus configured successfully!**\n\n"
                f"**Mode:** {mode_text}\n"
                f"**Status:** Enabled\n\n"
                f"If the gateway requires a callback/webhook URL, use:\n{callback_url}\n\n"
                f"Use `/viewgateways` to see all configured gateways.\n"
                f"Use `/togglegateway cryptomus` to enable/disable.",
                parse_mode='Markdown'
            )
        else:
            await query.edit_message_text(
                "❌ Failed to save Cryptomus configuration. Please try again."
            )
        
        # Clear user data
        context.user_data.clear()
        return ConversationHandler.END
    
    async def heleket_api_key(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Heleket API key input."""
        api_key = update.message.text.strip()
        
        if not api_key or len(api_key) < 10:
            await update.message.reply_text(
                "❌ Invalid API key. Please enter a valid Heleket API key:"
            )
            return HELEKET_API_KEY
        
        context.user_data['heleket_api_key'] = api_key
        
        await update.message.reply_text(
            "✅ API Key saved.\n\n"
            "Now please enter your **Heleket Shop ID**:",
            parse_mode='Markdown'
        )
        
        return HELEKET_SHOP_ID
    
    async def heleket_shop_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Heleket shop ID input."""
        shop_id = update.message.text.strip()
        
        if not shop_id:
            await update.message.reply_text(
                "❌ Invalid Shop ID. Please enter a valid Heleket Shop ID:"
            )
            return HELEKET_SHOP_ID
        
        context.user_data['heleket_shop_id'] = shop_id
        
        keyboard = [
            [InlineKeyboardButton("✅ Test Mode (Recommended)", callback_data="test_mode_yes")],
            [InlineKeyboardButton("🔴 Live Mode", callback_data="test_mode_no")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "✅ Shop ID saved.\n\n"
            "**Select mode:**\n"
            "• Test Mode - For testing (no real transactions)\n"
            "• Live Mode - Real transactions with real money\n\n"
            "⚠️ Use Test Mode first to verify everything works!",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
        
        return HELEKET_TEST_MODE
    
    async def heleket_test_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Handle Heleket test mode selection."""
        query = update.callback_query
        await query.answer()
        
        test_mode = query.data == "test_mode_yes"
        context.user_data['test_mode'] = test_mode
        
        # Compute callback URL tied to group id (unique per group)
        try:
            chat = update.effective_chat
            group_id = chat.id if chat and chat.type in ['group', 'supergroup'] else context.user_data.get('target_group')
        except Exception:
            group_id = None
        try:
            import config
            base = getattr(config, 'WEBHOOK_URL', '') or ''
            if base:
                callback_url = f"{base.rstrip('/')}/payments/heleket/{group_id or 'global'}"
            else:
                callback_url = f"https://your-domain.example/engagement-bot/payments/heleket/{group_id or 'global'}"
        except Exception:
            callback_url = f"https://your-domain.example/engagement-bot/payments/heleket/{group_id or 'global'}"

        # Save configuration
        config_data = {
            'api_key': context.user_data['heleket_api_key'],
            'shop_id': context.user_data['heleket_shop_id'],
            'test_mode': test_mode,
            'enabled': True,
            'metadata': {
                'callback_url': callback_url,
                'group_id': group_id
            }
        }
        
        success = await self.config_manager.set_gateway_config(
            'heleket',
            config_data,
            update.effective_user.id
        )
        
        if success:
            mode_text = "Test Mode" if test_mode else "Live Mode"
            await query.edit_message_text(
                f"✅ **Heleket configured successfully!**\n\n"
                f"**Mode:** {mode_text}\n"
                f"**Status:** Enabled\n\n"
                f"If the gateway requires a callback/webhook URL, use:\n{callback_url}\n\n"
                f"Use `/viewgateways` to see all configured gateways.\n"
                f"Use `/togglegateway heleket` to enable/disable.",
                parse_mode='Markdown'
            )
        else:
            await query.edit_message_text(
                "❌ Failed to save Heleket configuration. Please try again."
            )
        
        # Clear user data
        context.user_data.clear()
        return ConversationHandler.END
    
    async def cancel_setup(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Cancel the setup conversation."""
        await update.message.reply_text("❌ Gateway setup cancelled.")
        context.user_data.clear()
        return ConversationHandler.END
    
    async def view_gateways(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """View all configured payment gateways."""
        try:
            if not await admin_only(update, context):
                return
            
            configs = await self.config_manager.get_all_gateway_configs()
            
            if not configs:
                await update.message.reply_text(
                    "❌ No payment gateways configured yet.\n\n"
                    "Use `/setupgateway` to configure a payment gateway.",
                    parse_mode='Markdown'
                )
                return
            
            message = "💳 **Configured Payment Gateways**\n\n"
            
            for gateway_name, config in configs.items():
                status = "🟢 Enabled" if config['enabled'] else "🔴 Disabled"
                mode = "Test" if config['test_mode'] else "Live"
                
                message += f"**{gateway_name.upper()}**\n"
                message += f"• Status: {status}\n"
                message += f"• Mode: {mode}\n"
                
                if gateway_name == 'cryptomus':
                    message += f"• Merchant ID: {config['merchant_id'][:8]}...\n"
                elif gateway_name == 'heleket':
                    message += f"• Shop ID: {config['shop_id'][:8]}...\n"
                # Show callback URL snippet if stored
                meta = config.get('metadata') or ''
                try:
                    if meta:
                        # naive parse from str(dict)
                        if 'callback_url' in meta:
                            # extract between quotes
                            start = meta.find('callback_url')
                            url_start = meta.find("'", start)
                            url_end = meta.find("'", url_start+1)
                            callback_url = meta[url_start+1:url_end] if (url_start != -1 and url_end != -1) else None
                            if callback_url:
                                message += f"• Callback URL: {callback_url}\n"
                except Exception:
                    pass
                
                message += f"• Last Updated: {config['last_updated'][:10]}\n\n"
            
            message += "\n**Commands:**\n"
            message += "• `/setupgateway` - Configure new gateway\n"
            message += "• `/togglegateway <name>` - Enable/disable gateway\n"
            message += "• `/deletegateway <name>` - Remove gateway config"
            
            await update.message.reply_text(message, parse_mode='Markdown')
        
        except Exception as e:
            logger.error(f"Error in view_gateways: {e}")
            await update.message.reply_text("❌ Error viewing gateways.")
    
    async def toggle_gateway(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Toggle gateway enabled/disabled status."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/togglegateway <gateway_name>`\n\n"
                    "Example: `/togglegateway cryptomus`",
                    parse_mode='Markdown'
                )
                return
            
            gateway_name = context.args[0].lower()
            
            if gateway_name not in ['cryptomus', 'heleket']:
                await update.message.reply_text(
                    "❌ Invalid gateway name. Use 'cryptomus' or 'heleket'."
                )
                return
            
            config = await self.config_manager.get_gateway_config(gateway_name)
            
            if not config:
                await update.message.reply_text(
                    f"❌ Gateway '{gateway_name}' is not configured yet.\n\n"
                    f"Use `/setupgateway` to configure it first.",
                    parse_mode='Markdown'
                )
                return
            
            # Toggle status
            new_status = not config['enabled']
            success = await self.config_manager.enable_gateway(gateway_name, new_status)
            
            if success:
                status_text = "enabled" if new_status else "disabled"
                await update.message.reply_text(
                    f"✅ Gateway **{gateway_name}** has been {status_text}.",
                    parse_mode='Markdown'
                )
            else:
                await update.message.reply_text(
                    f"❌ Failed to toggle gateway status."
                )
        
        except Exception as e:
            logger.error(f"Error in toggle_gateway: {e}")
            await update.message.reply_text("❌ Error toggling gateway.")
    
    async def delete_gateway(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Delete gateway configuration."""
        try:
            if not await admin_only(update, context):
                return
            
            if len(context.args) < 1:
                await update.message.reply_text(
                    "Usage: `/deletegateway <gateway_name>`\n\n"
                    "Example: `/deletegateway cryptomus`\n\n"
                    "⚠️ This will permanently remove the gateway configuration!",
                    parse_mode='Markdown'
                )
                return
            
            gateway_name = context.args[0].lower()
            
            if gateway_name not in ['cryptomus', 'heleket']:
                await update.message.reply_text(
                    "❌ Invalid gateway name. Use 'cryptomus' or 'heleket'."
                )
                return
            
            config = await self.config_manager.get_gateway_config(gateway_name)
            
            if not config:
                await update.message.reply_text(
                    f"❌ Gateway '{gateway_name}' is not configured."
                )
                return
            
            success = await self.config_manager.delete_gateway_config(gateway_name)
            
            if success:
                await update.message.reply_text(
                    f"✅ Gateway **{gateway_name}** configuration has been deleted.",
                    parse_mode='Markdown'
                )
            else:
                await update.message.reply_text(
                    f"❌ Failed to delete gateway configuration."
                )
        
        except Exception as e:
            logger.error(f"Error in delete_gateway: {e}")
            await update.message.reply_text("❌ Error deleting gateway.")      
