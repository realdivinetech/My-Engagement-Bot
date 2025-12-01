"""
Payment-related command handlers.
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..payments.payment_service import PaymentService
from ..utils.formatters import format_amount


logger = logging.getLogger(__name__)


class PaymentHandlers:
    """Handlers for payment-related commands and callbacks."""

    def __init__(self, payment_service: PaymentService):
        """
        Initialize payment handlers.

        Args:
            payment_service: Payment service instance
        """
        self.payment_service = payment_service

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        message = update.effective_message
        if not message:
            return
        await message.reply_text(text, **kwargs)

    async def cmd_pay(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Show payment menu.
        Command: /pay
        """
        keyboard = [
            [
                InlineKeyboardButton("💳 Pay Fine", callback_data="pay:fine"),
                InlineKeyboardButton("💰 Paid Drop", callback_data="pay:drop"),
            ],
            [
                InlineKeyboardButton(
                    "📄 Pending Payments", callback_data="pay:pending"
                ),
                InlineKeyboardButton("❌ Close", callback_data="pay:close"),
            ],
        ]

        await self._reply(
            update,
            "💳 <b>Payment Menu</b>\n\n" "Choose an option:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def handle_payment_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ):
        """
        Handle payment-related callback queries.
        """
        query = update.callback_query
        await query.answer()

        data = query.data
        user = update.effective_user

        if data == "pay:fine":
            await self._show_fine_payment(query, user.id)
        elif data == "pay:drop":
            await self._show_drop_payment(query, user.id)
        elif data == "pay:pending":
            await self._show_pending_payments(query, user.id)
        elif data == "pay:close":
            await query.edit_message_text("Payment menu closed.")
        elif data == "pay:back":
            keyboard = [
                [
                    InlineKeyboardButton("💳 Pay Fine", callback_data="pay:fine"),
                    InlineKeyboardButton("💰 Paid Drop", callback_data="pay:drop"),
                ],
                [
                    InlineKeyboardButton(
                        "📄 Pending Payments", callback_data="pay:pending"
                    ),
                    InlineKeyboardButton("❌ Close", callback_data="pay:close"),
                ],
            ]
            await query.edit_message_text(
                "💳 <b>Payment Menu</b>\n\nChoose an option:",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
        elif data.startswith("pay:gateway:"):
            await self._process_gateway_selection(query, user.id, data)

    async def _show_fine_payment(self, query, user_id: int):
        """Show fine payment options."""
        keyboard = [
            [
                InlineKeyboardButton(
                    "💳 Cryptomus", callback_data="pay:gateway:fine:cryptomus"
                ),
                InlineKeyboardButton(
                    "💰 Heleket", callback_data="pay:gateway:fine:heleket"
                ),
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]

        await query.edit_message_text(
            "🚫 <b>Pay Fine to Unban</b>\n\n"
            "Amount: <b>$10.00 USD</b>\n\n"
            "Select payment method:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def _show_drop_payment(self, query, user_id: int):
        """Show paid drop options."""
        keyboard = [
            [
                InlineKeyboardButton(
                    "💳 Cryptomus", callback_data="pay:gateway:drop:cryptomus"
                ),
                InlineKeyboardButton(
                    "💰 Heleket", callback_data="pay:gateway:drop:heleket"
                ),
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]

        await query.edit_message_text(
            "💰 <b>Paid Drop Access</b>\n\n"
            "Amount: <b>$6.00 USD</b>\n\n"
            "Get one authorized drop without engagement requirement.\n\n"
            "Select payment method:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def _show_pending_payments(self, query, user_id: int):
        """Show user's pending payments."""
        pending = await self.payment_service.get_pending_payments(user_id)

        if not pending:
            await query.edit_message_text(
                "✅ No pending payments.",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]
                ),
            )
            return

        text = "📄 <b>Pending Payments</b>\n\n"
        for p in pending:
            text += f"• {p['purpose']}: {format_amount(p['amount'])}\n"
            text += f"  Gateway: {p['gateway'].title()}\n"
            text += f"  Created: {p['created_at'][:10]}\n\n"

        await query.edit_message_text(
            text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]
            ),
        )

    async def _process_gateway_selection(self, query, user_id: int, data: str):
        """Process gateway selection and create invoice."""
        parts = data.split(":")
        purpose = parts[2]  # "fine" or "drop"
        gateway = parts[3]  # "cryptomus" or "heleket"

        # Determine amount
        amount = 10.0 if purpose == "fine" else 6.0
        purpose_text = "Fine Payment" if purpose == "fine" else "Paid Drop Access"

        # Create payment
        result = await self.payment_service.create_payment(
            user_id=user_id, amount=amount, gateway=gateway, purpose=purpose_text
        )

        if not result.get("success"):
            await query.edit_message_text(
                f"❌ Payment creation failed: {result.get('error', 'Unknown error')}"
            )
            return

        # Show payment URL
        keyboard = [
            [InlineKeyboardButton("💳 Pay Now", url=result["payment_url"])],
            [
                InlineKeyboardButton(
                    "🔍 Check Status", callback_data=f"pay:check:{result['invoice_id']}"
                )
            ],
            [InlineKeyboardButton("❌ Cancel", callback_data="pay:close")],
        ]

        await query.edit_message_text(
            f"💳 <b>Payment Created</b>\n\n"
            f"Amount: {format_amount(amount)}\n"
            f"Purpose: {purpose_text}\n"
            f"Gateway: {gateway.title()}\n\n"
            f"Click 'Pay Now' to complete payment.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    # Compatibility command wrappers expected by main.py
    async def buy_drop_permission(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /buydrop command - show drop payment options."""
        try:
            keyboard = [
                [
                    InlineKeyboardButton(
                        "💳 Cryptomus", callback_data="pay:gateway:drop:cryptomus"
                    ),
                    InlineKeyboardButton(
                        "💰 Heleket", callback_data="pay:gateway:drop:heleket"
                    ),
                ],
                [InlineKeyboardButton("🔍 Pending", callback_data="pay:pending")],
            ]

            await self._reply(
                update,
                "💰 <b>Buy Drop Permission</b>\n\n"
                "Get one authorized drop without engagement requirement.\n\n"
                "Select a payment method:",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
        except Exception as e:
            logger.error(f"Error in buy_drop_permission: {e}")
            await self._reply(update, "❌ Error opening payment options.")

    async def check_payment_status(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /checkpayment <payment_id_or_invoice> - check payment status."""
        try:
            if not context.args or len(context.args) == 0:
                await self._reply(
                    update, "Usage: /checkpayment <payment_id_or_invoice>"
                )
                return

            identifier = context.args[0]
            result = await self.payment_service.check_payment_status(identifier)

            if result:
                status = result.get("status", "unknown")
                invoice_id = result.get("invoice_id", identifier)
                await self._reply(
                    update,
                    f"✅ Payment Status\n\nInvoice: {invoice_id}\nStatus: {status}",
                )
            else:
                await self._reply(update, "❌ Could not determine payment status.")
        except Exception as e:
            logger.error(f"Error in check_payment_status command: {e}")
            await self._reply(update, "❌ Error checking payment status.")
