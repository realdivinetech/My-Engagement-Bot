"""
Payment-related command handlers.
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..payments.payment_service import PaymentService
from ..utils.formatters import format_amount
from ..utils.validators import validate_amount, validate_twitter_link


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
        try:
            context.user_data["last_view"] = "pay_menu"
        except Exception:
            pass
        keyboard = [
            [
                InlineKeyboardButton("💳 Pay Fine", callback_data="pay:fine"),
                InlineKeyboardButton("💰 Paid Drop", callback_data="pay:drop"),
            ],
            [
                InlineKeyboardButton(
                    "🪪 Subscribe Group", callback_data="pay:choosegroup:subscribe"
                ),
                InlineKeyboardButton("➕ Add Funds", callback_data="pay:add_funds"),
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

    async def cmd_pay_fine(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if getattr(update.effective_chat, "type", None) != "private":
            await self._reply(update, "❌ Run payment commands in bot DM.")
            return
        keyboard = [
            [InlineKeyboardButton("💰 Heleket", callback_data="pay:gateway:fine:heleket")],
            [InlineKeyboardButton("⚡ Use Balance", callback_data="pay:charge:fine")],
            [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:fine")],
            [InlineKeyboardButton("📄 Pending", callback_data="pay:pending")],
        ]
        amt = getattr(__import__('config'), 'DEFAULT_FINE_AMOUNT', 5.0)
        await self._reply(
            update,
            f"🚫 <b>Pay Fine to Unban</b>\n\nAmount: <b>${amt:.2f} USD</b>\n\nSelect a payment method:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def cmd_pay_unmute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if getattr(update.effective_chat, "type", None) != "private":
            await self._reply(update, "❌ Run payment commands in bot DM.")
            return
        keyboard = [
            [InlineKeyboardButton("💰 Heleket", callback_data="pay:gateway:unmute:heleket")],
            [InlineKeyboardButton("⚡ Use Balance", callback_data="pay:charge:unmute")],
            [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:unmute")],
            [InlineKeyboardButton("📄 Pending", callback_data="pay:pending")],
        ]
        try:
            amt = float(getattr(__import__('config'), 'DEFAULT_MUTE_FINE', 1.0))
        except Exception:
            amt = 1.0
        await self._reply(
            update,
            f"🔇 <b>Pay to Unmute</b>\n\nAmount: <b>${amt:.2f} USD</b>\n\nSelect a payment method:",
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

        # Enforce DM-only for payment flows
        try:
            if getattr(update.effective_chat, "type", None) != "private":
                await query.edit_message_text("❌ Run payment actions in bot DM.")
                return
        except Exception:
            pass

        data = query.data
        user = update.effective_user

        if data == "user_balance":
            try:
                context.user_data["last_view"] = "balance"
            except Exception:
                pass
            await self._show_user_balance(query, user.id)
        elif data == "pay:fine":
            await self._show_fine_payment(query, user.id)
        elif data == "pay:drop":
            await self._show_drop_payment(query, user.id)
        elif data in ("payment:add_funds", "pay:add_funds"):
            try:
                origin = context.user_data.get("last_view") or "pay_menu"
                context.user_data["addfunds_origin"] = origin
            except Exception:
                pass
            await self._show_add_funds(query, user.id, context)
        elif data == "ub:pending":
            await self._show_pending_payments(query, user.id, context, origin="balance")
        elif data == "pay:pending":
            await self._show_pending_payments(query, user.id, context, origin="pay")
        elif data == "ub:group_balance":
            groups = await self.payment_service.db.get_all_groups()
            eligible = []
            for g in groups:
                gid = g.get("chat_id")
                try:
                    reg = await self.payment_service.db.get_group_registrar(int(gid))
                except Exception:
                    reg = None
                if reg and int(reg) == int(user.id):
                    eligible.append(g)
                    continue
                try:
                    cm = await query.bot.get_chat_member(int(gid), int(user.id))
                    if getattr(cm, "status", None) in {"administrator", "creator"}:
                        eligible.append(g)
                except Exception:
                    pass
            if not eligible:
                await query.edit_message_text(
                    "⚠️ No groups associated with your account.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="user_balance")]]),
                )
                return
            rows = []
            for g in eligible[:10]:
                gid = g.get("chat_id")
                title = g.get("title") or str(gid)
                rows.append([InlineKeyboardButton(title, callback_data=f"ub:group:{gid}")])
            rows.append([InlineKeyboardButton("⬅️ Back", callback_data="user_balance")])
            await query.edit_message_text(
                "👥 <b>Select Group</b>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        elif data == "pay:close":
            await query.edit_message_text("Payment menu closed.")
        elif data == "pay:back":
            try:
                context.user_data["last_view"] = "pay_menu"
            except Exception:
                pass
            keyboard = [
                [
                    InlineKeyboardButton("💳 Pay Fine", callback_data="pay:fine"),
                    InlineKeyboardButton("💰 Paid Drop", callback_data="pay:drop"),
                ],
                [
                    InlineKeyboardButton(
                        "🪪 Subscribe Group", callback_data="pay:choosegroup:subscribe"
                    ),
                    InlineKeyboardButton("➕ Add Funds", callback_data="pay:add_funds"),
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
            await self._process_gateway_selection(query, user.id, data, context)
        elif data.startswith("pay:choosegroup:"):
            purpose = data.split(":")[2]
            groups = await self.payment_service.db.get_all_groups()
            if not groups:
                await query.edit_message_text(
                    "⚠️ No groups available.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="user_balance")]]),
                )
                return
            rows = []
            for g in groups[:10]:
                gid = g.get("chat_id")
                title = g.get("title") or str(gid)
                rows.append([InlineKeyboardButton(title, callback_data=f"pay:group:{purpose}:{gid}")])
            rows.append([InlineKeyboardButton("⬅️ Back", callback_data="user_balance")])
            await query.edit_message_text(
                "🎯 <b>Select Group</b>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        elif data.startswith("pay:group:"):
            parts = data.split(":")
            purpose = parts[2]
            try:
                chat_id = int(parts[3])
            except Exception:
                chat_id = None
            context.user_data["pay_group_id"] = chat_id
            if purpose == "fine":
                await self._show_fine_payment(query, user.id)
            elif purpose == "drop":
                await self._show_drop_payment(query, user.id)
            elif purpose == "unmute":
                await self._show_unmute_payment(query, user.id, context)
            elif purpose == "subscribe":
                await self._show_subscribe_payment(query, user.id, context)
            elif purpose == "addfunds":
                await self._show_add_funds(query, user.id, context)
            else:
                await query.edit_message_text("✅ Group selected.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="user_balance")]]))
        elif data.startswith("pay:charge:"):
            purpose = data.split(":")[2]
            chat_id = context.user_data.get("pay_group_id")
            if purpose == "fine":
                amount = getattr(__import__('config'), 'DEFAULT_FINE_AMOUNT', 5.0)
                try:
                    if chat_id:
                        gi = await self.payment_service.db.get_group(chat_id)
                        amount = float(gi.get("fine_amount", amount)) if gi else amount
                except Exception:
                    pass
                purpose_text = "fine"
            elif purpose == "drop":
                amount = 6.0
                try:
                    if chat_id:
                        gi = await self.payment_service.db.get_group(chat_id)
                        amount = float(gi.get("drop_payment_amount", amount)) if gi else amount
                except Exception:
                    pass
                purpose_text = "drop_permission"
            elif purpose == "unmute":
                try:
                    base_amt = float(getattr(__import__('config'), 'DEFAULT_MUTE_FINE', 1.0))
                except Exception:
                    base_amt = 1.0
                amount = base_amt
                try:
                    if chat_id:
                        key = f"mute_fine_amount:{chat_id}"
                        val = await self.payment_service.db.get_config_value(key)
                        if val:
                            amount = float(val)
                except Exception:
                    pass
                purpose_text = "unmute_fine"
            else:
                await query.edit_message_text("❌ Unsupported balance charge.")
                return
            result = await self.payment_service.process_balance_charge(user.id, amount, chat_id, purpose_text)
            if not result.get("success"):
                err = result.get("error") or "Insufficient balance"
                kb = [
                    [InlineKeyboardButton("➕ Add Funds", callback_data="pay:add_funds")],
                    [InlineKeyboardButton("💰 Pay by Heleket", callback_data=f"pay:gateway:{purpose}:heleket")],
                    [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
                ]
                await query.edit_message_text(
                    f"❌ {err}",
                    reply_markup=InlineKeyboardMarkup(kb),
                )
                return
            if purpose_text == "unmute_fine" and chat_id:
                try:
                    from telegram import ChatPermissions
                    perms = ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True,
                    )
                    await context.bot.restrict_chat_member(chat_id, user.id, permissions=perms)
                except Exception:
                    pass
            if purpose_text == "fine" and chat_id:
                try:
                    await context.bot.unban_chat_member(chat_id, user.id)
                    link = None
                    try:
                        link_obj = await context.bot.create_chat_invite_link(chat_id, member_limit=1)
                        link = getattr(link_obj, "invite_link", None)
                    except Exception:
                        link = None
                    if link:
                        await context.bot.send_message(chat_id=user.id, text=f"🔗 Rejoin link: {link}")
                except Exception:
                    pass
            if purpose_text == "drop_permission":
                try:
                    await context.bot.send_message(chat_id=user.id, text="✅ Payment confirmed. Reply here with your X/Twitter link to queue it for the next session.")
                except Exception:
                    pass
            await query.edit_message_text(
                f"✅ Charged ${amount:.2f} from balance for {purpose_text.replace('_',' ').title()}.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]),
            )
        elif data.startswith("pay:check:"):
            parts = data.split(":")
            invoice_id = parts[2] if len(parts) > 2 else None
            if not invoice_id:
                await query.answer("❌ Invalid payment reference.")
                return
            try:
                result = await self.payment_service.check_payment_status(invoice_id)
            except Exception:
                await query.answer("❌ Error checking payment status.")
                return
            status = result.get("status", "unknown")
            if status == "completed":
                try:
                    await self.payment_service.process_payment_completion(invoice_id)
                except Exception:
                    pass
                purpose = None
                chat_id = None
                user_id = None
                try:
                    rec = await self.payment_service.db.get_payment_by_identifier(invoice_id)
                    purpose = (rec or {}).get("purpose")
                    chat_id = (rec or {}).get("chat_id")
                    user_id = (rec or {}).get("user_id")
                except Exception:
                    pass
                if purpose == "fine" and chat_id and user_id:
                    try:
                        await context.bot.unban_chat_member(chat_id, user_id)
                        link = None
                        try:
                            link_obj = await context.bot.create_chat_invite_link(chat_id, member_limit=1)
                            link = getattr(link_obj, "invite_link", None)
                        except Exception:
                            link = None
                        txt = "✅ Payment confirmed. Ban lifted."
                        if link:
                            txt += f"\n\n🔗 Invite: {link}"
                        await query.edit_message_text(
                            txt,
                            reply_markup=InlineKeyboardMarkup(
                                [[InlineKeyboardButton("⬅️ Back", callback_data="user_balance")]]
                            ),
                        )
                        return
                    except Exception:
                        pass
                if purpose == "unmute_fine" and chat_id and user_id:
                    try:
                        from telegram import ChatPermissions
                        perms = ChatPermissions(
                            can_send_messages=True,
                            can_send_media_messages=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True,
                        )
                        await context.bot.restrict_chat_member(chat_id, user_id, permissions=perms)
                    except Exception:
                        pass
                await query.edit_message_text(
                    "✅ Payment confirmed. Your purchase has been processed.",
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("⬅️ Back", callback_data="pay:back")]]
                    ),
                )
            else:
                back_target = "user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"
                await query.edit_message_text(
                    f"🔍 Payment status: {status}",
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("🔄 Check Again", callback_data=f"pay:check:{invoice_id}")],
                         [InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]
                    ),
                )
        elif data.startswith("check_payment_"):
            # Support legacy "check_payment_{id}" tokens used in some keyboards
            payment_id = data.split("_")[2]
            try:
                payment_status = await self.payment_service.check_payment_status(payment_id)
            except Exception:
                await query.edit_message_text(
                    "❌ Error checking payment status.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"))]]),
                )
                return
            inv = payment_status.get("invoice_id", str(payment_id))
            gw = (payment_status.get("gateway") or "Heleket").title()
            status = payment_status.get("status", "unknown")
            if status == "completed":
                await query.edit_message_text(
                    f"✅ <b>Payment Confirmed</b>\n\nInvoice: <code>{inv}</code>\nGateway: {gw}",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"))]]),
                )
            elif status == "pending":
                await query.edit_message_text(
                    f"⏳ <b>Payment Pending</b>\n\nInvoice: <code>{inv}</code>\nGateway: {gw}",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("🔄 Check Again", callback_data=f"check_payment_{payment_id}")],
                        [InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"))],
                    ]),
                )
            else:
                await query.edit_message_text(
                    f"❌ <b>Payment {status.title()}</b>\n\nInvoice: <code>{inv}</code>\nGateway: {gw}",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("🔄 Check Again", callback_data=f"check_payment_{payment_id}")],
                        [InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"))],
                    ]),
                )

        elif data.startswith("get_payment_link_"):
            pid = data.split("_")[3] if len(data.split("_")) > 3 else None
            record = None
            try:
                if pid:
                    record = await self.payment_service.db.get_payment_by_identifier(pid)
            except Exception:
                record = None
            url = None
            try:
                meta = record.get("metadata") if record else None
                if meta:
                    import json as _json
                    obj = _json.loads(meta)
                    url = obj.get("payment_url")
            except Exception:
                url = None
            back_target = "user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"
            if url:
                kb = [[InlineKeyboardButton("💳 Open Link", url=url)], [InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]
                await query.edit_message_text("🔗 Payment link recovered.", reply_markup=InlineKeyboardMarkup(kb))
            else:
                kb = [[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]
                await query.edit_message_text("❌ Payment link not available.", reply_markup=InlineKeyboardMarkup(kb))

        elif data.startswith("cancel_payment_"):
            pid = data.split("_")[2] if len(data.split("_")) > 2 else None
            rec = None
            try:
                if pid:
                    rec = await self.payment_service.db.get_payment_by_identifier(pid)
            except Exception:
                rec = None
            inv = (rec or {}).get("invoice_id")
            if inv:
                try:
                    await self.payment_service.db.update_payment_status(inv, "expired")
                except Exception:
                    pass
            back_target = "user_balance" if context.user_data.get("pending_origin") == "balance" else "pay:pending"
            kb = [[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]
            await query.edit_message_text("❌ Payment cancelled.", reply_markup=InlineKeyboardMarkup(kb))

        elif data.startswith("ub:group:"):
            try:
                gid = int(data.split(":")[2])
            except Exception:
                gid = None
            if not gid:
                await query.answer("Invalid group")
                return
            gb = await self.payment_service.db.get_group_balance(gid)
            title = None
            try:
                gi = await self.payment_service.db.get_group(gid)
                title = gi.get("title") if gi else None
            except Exception:
                title = None
            text = (
                f"👥 <b>Group Balance</b>\n\n"
                f"Group: <b>{title or gid}</b>\n"
                f"Balance: <b>${gb:.2f}</b> USD\n"
            )
            await query.edit_message_text(
                text,
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="ub:group_balance")]]),
            )

    async def _show_fine_payment(self, query, user_id: int):
        """Show fine payment options."""
        keyboard = [
            [
                InlineKeyboardButton(
                    "💰 Heleket", callback_data="pay:gateway:fine:heleket"
                )
            ],
            [InlineKeyboardButton("⚡ Use Balance", callback_data="pay:charge:fine")],
            [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:fine")],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]
        amt = getattr(__import__('config'), 'DEFAULT_FINE_AMOUNT', 5.0)
        await query.edit_message_text(
            "🚫 <b>Pay Fine to Unban</b>\n\n"
            f"Amount: <b>${amt:.2f} USD</b>\n\n"
            "Select payment method:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def _show_unmute_payment(self, query, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        keyboard = [
            [InlineKeyboardButton("💰 Heleket", callback_data="pay:gateway:unmute:heleket")],
            [InlineKeyboardButton("⚡ Use Balance", callback_data="pay:charge:unmute")],
            [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:unmute")],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]
        try:
            amt = float(getattr(__import__('config'), 'DEFAULT_MUTE_FINE', 1.0))
        except Exception:
            amt = 1.0
        await query.edit_message_text(
            "🔇 <b>Pay to Unmute</b>\n\n"
            f"Amount: <b>${amt:.2f} USD</b>\n\n"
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
            [InlineKeyboardButton("⚡ Use Balance", callback_data="pay:charge:drop")],
            [InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:drop")],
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

    async def _show_user_balance(self, query, user_id: int):
        bal = await self.payment_service.db.get_user_balance(user_id)
        text = (
            f"👛 <b>Your Balance</b>\n\n"
            f"Balance: <b>${bal:.2f}</b> USD\n\n"
            "Use balance for drop or fine if sufficient."
        )
        keyboard = [
            [
                InlineKeyboardButton("➕ Add Funds", callback_data="pay:add_funds"),
                InlineKeyboardButton("📄 Pending", callback_data="pay:pending"),
            ],
            [
                InlineKeyboardButton("👥 Group Balance", callback_data="ub:group_balance"),
                InlineKeyboardButton("🎯 Select Group", callback_data="pay:choosegroup:addfunds"),
            ],
            [
                InlineKeyboardButton("⚡ Use Drop", callback_data="pay:charge:drop"),
                InlineKeyboardButton("🚫 Use Fine", callback_data="pay:charge:fine"),
            ],
        ]
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))

    async def _show_subscribe_payment(self, query, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        fee = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
        keyboard = [
            [InlineKeyboardButton("💰 Heleket", callback_data="pay:gateway:subscribe:heleket")],
            [InlineKeyboardButton("⬅️ Back", callback_data="pay:back")],
        ]
        await query.edit_message_text(
            "🪪 <b>Subscribe Group</b>\n\n"
            f"Monthly fee: <b>${fee:.2f} USD</b>\n\n"
            "This activates the bot in the selected group.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def _show_add_funds(self, query, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        context.user_data["awaiting_addfunds_amount"] = True
        origin = context.user_data.get("addfunds_origin") or "pay_menu"
        back_target = "user_balance" if origin == "balance" else "pay:back"
        keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]
        await query.edit_message_text(
            "➕ <b>Add Funds</b>\n\nEnter amount in USD (e.g., 10.00)\nMinimum: <b>$1.00</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def _show_pending_payments(self, query, user_id: int, context: ContextTypes.DEFAULT_TYPE, origin: str = "pay"):
        """Show user's pending payments."""
        try:
            context.user_data["pending_origin"] = origin
        except Exception:
            pass
        pending = await self.payment_service.get_pending_payments(user_id)

        if not pending:
            await query.edit_message_text(
                "✅ No pending payments.",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if origin == "balance" else "pay:back"))]]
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
                    InlineKeyboardButton(f"🔄 Check #{pid}", callback_data=f"check_payment_{pid}"),
                    InlineKeyboardButton(f"🔗 Link #{pid}", callback_data=f"get_payment_link_{pid}"),
                    InlineKeyboardButton(f"❌ Cancel #{pid}", callback_data=f"cancel_payment_{pid}")
                ])

        # Limit buttons to the first 5 to avoid huge keyboards
        keyboard_rows = keyboard_rows[:5]
        keyboard_rows.append([InlineKeyboardButton("⬅️ Back", callback_data=("user_balance" if origin == "balance" else "pay:back"))])

        await query.edit_message_text(
            text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
        )

    async def _process_gateway_selection(self, query, user_id: int, data: str, context: ContextTypes.DEFAULT_TYPE):
        """Process gateway selection and create invoice."""
        parts = data.split(":")
        purpose = parts[2]
        gateway = parts[3]

        # Determine amount
        if purpose == "fine":
            amount = getattr(__import__('config'), 'DEFAULT_FINE_AMOUNT', 5.0)
            purpose_text = "fine"
        elif purpose == "drop":
            amount = 6.0
            purpose_text = "drop_permission"
        elif purpose == "unmute":
            try:
                base_amt = float(getattr(__import__('config'), 'DEFAULT_MUTE_FINE', 1.0))
            except Exception:
                base_amt = 1.0
            chat_id = context.user_data.get("pay_group_id") if hasattr(context, "user_data") else None
            amount = base_amt
            if chat_id:
                try:
                    key = f"mute_fine_amount:{chat_id}"
                    val = await self.payment_service.db.get_config_value(key)
                    if val:
                        amount = float(val)
                except Exception:
                    pass
            purpose_text = "unmute_fine"
        elif purpose == "subscribe":
            chat_id = context.user_data.get("pay_group_id") if hasattr(context, "user_data") else None
            amount = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
            purpose_text = "group_subscription"
        elif purpose == "custombot":
            amount = getattr(__import__('config'), 'CUSTOM_BOT_FEE_USD', 20.0)
            purpose_text = "custom_bot_fee"
        elif purpose == "addfunds":
            amount = context.user_data.get("addfunds_amount")
            if amount is None:
                # Require explicit amount entry before creating payment
                context.user_data["awaiting_addfunds_amount"] = True
                origin = context.user_data.get("addfunds_origin") or "pay_menu"
                back_target = "user_balance" if origin == "balance" else "pay:back"
                await query.edit_message_text(
                    "➕ <b>Add Funds</b>\n\nEnter amount in USD (minimum $1.00)",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]),
                )
                return
            purpose_text = "add_funds"
        elif purpose == "addgroupfunds":
            chat_id = context.user_data.get("pay_group_id") if hasattr(context, "user_data") else None
            amount = context.user_data.get("addfunds_amount")
            if amount is None:
                context.user_data["awaiting_addfunds_amount"] = True
                origin = context.user_data.get("addfunds_origin") or "pay_menu"
                back_target = "user_balance" if origin == "balance" else "pay:back"
                await query.edit_message_text(
                    "➕ <b>Add Group Funds</b>\n\nEnter amount in USD (minimum $1.00)",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]]),
                )
                return
            purpose_text = "add_group_funds"
        else:
            amount = 6.0
            purpose_text = purpose

        chat_id = context.user_data.get("pay_group_id") if hasattr(context, "user_data") else None
        result = await self.payment_service.create_payment(
            user_id=user_id, amount=amount, gateway=gateway, purpose=purpose_text, chat_id=chat_id
        )

        if not result.get("success"):
            await query.edit_message_text(
                f"❌ Payment creation failed: {result.get('error', 'Unknown error')}"
            )
            return

        if purpose == "custombot":
            try:
                req_id = context.user_data.get("custombot_request_id")
                if req_id:
                    import json as _json
                    meta_str = _json.dumps({"custombot_request_id": int(req_id)})
                    await self.payment_service.db.update_payment_metadata(result["invoice_id"], meta_str)
            except Exception:
                pass

        # Show payment URL
        keyboard = [
            [InlineKeyboardButton("💳 Pay Now", url=result["payment_url"])],
            [InlineKeyboardButton("🔍 Check Status", callback_data=f"check_payment_{result['payment_id']}")],
            [InlineKeyboardButton("❌ Cancel", callback_data=f"cancel_payment_{result['payment_id']}")],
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

    async def handle_payment_text_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if not message or not getattr(message, "text", None):
            return
        try:
            chat = update.effective_chat
            user = update.effective_user
        except Exception:
            chat = None
            user = None
        if chat and getattr(chat, "type", None) == "private":
            text = (message.text or "").strip()
            if validate_twitter_link(text):
                try:
                    recent_chat = await self.payment_service.db.get_recent_drop_permission_chat(int(user.id)) if user else None
                except Exception:
                    recent_chat = None
                if recent_chat:
                    try:
                        has_perm = await self.payment_service.db.check_paid_drop_permission(int(recent_chat), int(user.id))
                    except Exception:
                        has_perm = False
                    if has_perm:
                        try:
                            await self.payment_service.db.add_pending_paid_drop(int(recent_chat), int(user.id), text)
                        except Exception:
                            pass
                        try:
                            await self.payment_service.db.use_paid_drop_permission(int(recent_chat), int(user.id))
                        except Exception:
                            pass
                        try:
                            await self._reply(update, "✅ Your link has been queued and will be posted automatically when the session starts.")
                        except Exception:
                            pass
                        return
                try:
                    await self._reply(update, "❌ No active paid drop permission found.")
                except Exception:
                    pass
                return
        if context.user_data.get("awaiting_addfunds_amount"):
            context.user_data.pop("awaiting_addfunds_amount", None)
            text = message.text.strip()
            try:
                amount = float(text)
            except Exception:
                amount = None
            if amount is None or not validate_amount(amount):
                context.user_data["awaiting_addfunds_amount"] = True
                origin = context.user_data.get("addfunds_origin") or "pay_menu"
                back_target = "user_balance" if origin == "balance" else "pay:back"
                kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=back_target)]])
                await self._reply(update, "❌ Invalid amount. Enter 1.00–1000.00 USD.", reply_markup=kb)
                return
            context.user_data["addfunds_amount"] = amount
            origin = context.user_data.get("addfunds_origin") or "pay_menu"
            back_target = "user_balance" if origin == "balance" else "pay:back"
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Heleket", callback_data="pay:gateway:addfunds:heleket")],
                [InlineKeyboardButton("⬅️ Back", callback_data=back_target)],
            ])
            await self._reply(
                update,
                f"➕ <b>Add Funds</b>\n\nAmount: <b>${amount:.2f} USD</b>\n\nSelect payment method:",
                parse_mode="HTML",
                reply_markup=kb,
            )

    # Compatibility command wrappers expected by main.py
    async def buy_drop_permission(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /buydrop command - show drop payment options."""
        try:
            if getattr(update.effective_chat, "type", None) != "private":
                await self._reply(update, "❌ Run payment commands in bot DM.")
                return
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
            if getattr(update.effective_chat, "type", None) != "private":
                await self._reply(update, "❌ Run payment commands in bot DM.")
                return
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
