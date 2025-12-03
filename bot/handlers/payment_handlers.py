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
        elif data == "payment:add_funds":
            await self._show_add_funds(query, user.id)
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
        elif data.startswith("pay:check:"):
            # Poll payment status on-demand for environments without webhook
            try:
                parts = data.split(":")
                invoice_id = parts[2] if len(parts) > 2 else None
                if not invoice_id:
                    await query.answer("❌ Invalid payment reference.")
                    return
                result = await self.payment_service.check_payment_status(invoice_id)
                status = result.get("status", "unknown")
                if status == "completed":
                    await self.payment_service.process_payment_completion(invoice_id)
                    await query.edit_message_text(
                        "✅ Payment confirmed. Your purchase has been processed.",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]
                        ),
                    )
                else:
                    await query.edit_message_text(
                        f"🔍 Payment status: {status}",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("🔄 Check Again", callback_data=f"pay:check:{invoice_id}")],
                             [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]
                        ),
                    )
            except Exception:
                await query.answer("❌ Error checking payment status.")

    async def _show_fine_payment(self, query, user_id: int):
        """Show fine payment options."""
        keyboard = [
            [
                InlineKeyboardButton(
                    "💰 Heleket", callback_data="pay:gateway:fine:heleket"
                )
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
                    "💰 Heleket", callback_data="pay:gateway:drop:heleket"
                )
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

    async def _show_add_funds(self, query, user_id: int):
        amt = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
        keyboard = [
            [InlineKeyboardButton("➕ Heleket", callback_data="pay:gateway:addfunds:heleket")],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]
        await query.edit_message_text(
            f"➕ <b>Add Funds</b>\n\nAmount: <b>${amt:.2f} USD</b>\n\nSelect payment method:",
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
        keyboard_rows = []
        for p in pending:
            pid = p.get("id")
            inv = p.get("invoice_id") or pid
            text += f"• {p['purpose']}: {format_amount(p['amount'])}\n"
            text += f"  Gateway: {p['gateway'].title()}\n"
            text += f"  Invoice: <code>{inv}</code>\n"
            text += f"  Created: {p['created_at'][:16]}\n\n"
            if pid:
                keyboard_rows.append([
                    InlineKeyboardButton(
                        f"🔄 Check #{pid}", callback_data=f"check_payment_{pid}"
                    )
                ])

        # Limit buttons to the first 5 to avoid huge keyboards
        keyboard_rows = keyboard_rows[:5]
        keyboard_rows.append([InlineKeyboardButton("⬅️ Back", callback_data="pay:back")])

        await query.edit_message_text(
            text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
        )

    async def _process_gateway_selection(self, query, user_id: int, data: str):
        """Process gateway selection and create invoice."""
        parts = data.split(":")
        purpose = parts[2]
        gateway = parts[3]  # "cryptomus" or "heleket"

        # Determine amount
        if purpose == "fine":
            amount = 10.0
            purpose_text = "fine"
        elif purpose == "drop":
            amount = 6.0
            purpose_text = "drop_permission"
        elif purpose == "addfunds":
            amount = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
            purpose_text = "add_funds"
        else:
            amount = 6.0
            purpose_text = purpose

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
                    "🔍 Check Status", callback_data=f"check_payment_{result['payment_id']}"
                )
            ],
            [InlineKeyboardButton("❌ Cancel", callback_data="pay:close")],
        ]

        await query.edit_message_text(
            f"💳 <b>Payment Created</b>\n\n"
            f"Amount: {format_amount(amount)}\n"
            f"Purpose: {purpose_text.replace('_',' ').title()}\n"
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
                        "💰 Heleket", callback_data="pay:gateway:drop:heleket"
                    )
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
