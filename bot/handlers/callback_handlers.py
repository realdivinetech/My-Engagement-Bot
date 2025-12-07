"""
Callback handlers for the engagement bot.
Handles all inline keyboard button callbacks.
"""

import logging
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from ..database.db_manager import DatabaseManager
from ..services.session_service import SessionService
from ..services.topic_service import TopicService
from ..payments.payment_service import PaymentService
from ..handlers.ban_handlers import BanHandlers
from ..utils.constants import TOPIC_MODES, DEFAULT_LINKS_COUNT
from ..services.reaction_service import ReactionService
from ..utils.formatters import format_admin_stats, format_topic_list, format_user_stats
from ..utils.messaging import safe_send_dm

logger = logging.getLogger(__name__)


class CallbackHandlers:
    """Handles all callback query interactions."""

    def __init__(
        self, db_manager: DatabaseManager, payment_service: PaymentService, db_file: str
    ):
        self.db_manager = db_manager
        self.session_service = SessionService(db_manager)
        self.topic_service = TopicService(db_manager)
        self.payment_service = payment_service
        self.ban_handlers = BanHandlers(db_manager, db_file)

    async def handle_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Main callback handler - routes callbacks based on data."""
        try:
            query = update.callback_query
            if not query:
                logger.warning(
                    "handle_callback called but update.callback_query is None"
                )
                return

            # Log incoming callback for debugging unresponsive-button issues
            callback_data = query.data or ""
            user_id = update.effective_user.id if update.effective_user else None
            chat_id = update.effective_chat.id if update.effective_chat else None
            message_id = query.message.message_id if query.message else None
            logger.info(
                f"CallbackQuery received: user_id={user_id} chat_id={chat_id} "
                f"message_id={message_id} data={callback_data}"
            )

            # Acknowledge quickly so the client doesn't show a loading state
            try:
                await query.answer()
            except Exception:
                # Best-effort — keep processing even if answer fails
                logger.exception("Failed to answer callback query")

            # Robust routing: normalize token (left of first ':') and route
            token = callback_data.split(":", 1)[0]

            # Admin-related tokens (legacy patterns included)
            admin_tokens = {
                "admin_stats",
                "admin_topics",
                "admin_sessions",
                "admin_payments",
                "admin_bans",
                "admin_leaderboard",
                "admin_group_list",
                "admin_menu",
                "admin_exit",
                "group_select",
                "action",
                "add_topic",
                "edit_topic",
                "payment_history",
                "pending_payments",
                "set_fine",
                "set_drop_payment",
                "balance",
            }

            # Payment-related tokens
            payment_tokens = {
                "payment",
                "check_payment",
                "cancel_payment",
                "buydrop",
                "pay",
                "pay:close",
                "pay:back",
                "buy_drop",
            }

            # Ban/defaulter tokens
            ban_tokens = {
                "ban",
                "unban",
                "mute",
                "unmute",
                "bandefaulters",
                "mutedefaulters",
                "warndefaulters",
                "view_active_bans",
                "ban_history",
            }

            # Topic tokens
            topic_tokens = {
                "topic",
                "topic_manage",
                "topic_approve",
                "topic_unapprove",
                "topic_mode",
                "topic_set_links",
                "topic_set_signout",
            }

            # Session/manual/general tokens
            general_tokens = {
                "show_manual",
                "show_rules",
                "manual",
                "manual_close",
                "manual_next",
                "manual_prev",
                "manual_",
                "nreact",
                "nav",
            }

            # Determine handler
            try:
                if (
                    token.startswith("admin")
                    or token in admin_tokens
                    or token == "group_select"
                    or token == "action"
                ):
                    logger.info(f"Dispatching to admin handler for token={token}")
                    await self._handle_admin_callback(update, context, callback_data)
                elif token.startswith("user") or callback_data.startswith("user_"):
                    logger.info(f"Dispatching to user handler for token={token}")
                    await self._handle_user_callback(update, context, callback_data)
                elif (
                    token in payment_tokens
                    or callback_data.startswith("check_payment_")
                    or callback_data.startswith("pay_drop_")
                    or callback_data.startswith("pay_addfunds_")
                    or callback_data.startswith("get_payment_link_")
                ):
                    logger.info(f"Dispatching to payment handler for token={token}")
                    await self._handle_payment_callback(update, context, callback_data)
                elif token in ban_tokens or callback_data.startswith(
                    ("ban_", "unban", "mute", "unmute")
                ):
                    logger.info(f"Dispatching to ban handler for token={token}")
                    await self._handle_ban_callback(update, context, callback_data)
                elif token in topic_tokens or token.startswith("topic"):
                    logger.info(f"Dispatching to topic handler for token={token}")
                    await self._handle_topic_callback(update, context, callback_data)
                elif (
                    token.startswith("session")
                    or token in general_tokens
                    or callback_data.startswith("manual_")
                ):
                    logger.info(
                        f"Dispatching to session/general handler for token={token}"
                    )
                    # Prefer session handler for explicit session_ tokens, otherwise general
                    if token.startswith("session"):
                        await self._handle_session_callback(
                            update, context, callback_data
                        )
                    else:
                        await self._handle_general_callback(
                            update, context, callback_data
                        )
                else:
                    logger.info(
                        f"Dispatching to general handler (fallback) for token={token}"
                    )
                    await self._handle_general_callback(update, context, callback_data)
            except Exception:
                logger.exception(
                    f"Error dispatching callback token={token} data={callback_data}"
                )

        except Exception:
            # Log full exception with stack trace for diagnostics
            logger.exception("Unhandled error in handle_callback")
            try:
                # Try to notify the user if possible
                if update and getattr(update, "callback_query", None):
                    await update.callback_query.answer("❌ Error processing request.")
            except Exception:
                logger.exception("Failed to send error answer to user")

    async def _handle_admin_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle admin-related callbacks."""
        try:
            query = update.callback_query
            # Resolve target group from DM state if available
            chat_id = context.user_data.get("target_group") or update.effective_chat.id

            if callback_data.startswith("group_select:"):
                gid = int(callback_data.split(":")[1])
                user_id = update.effective_user.id if update.effective_user else None
                try:
                    superadmin = user_id in getattr(__import__('config'), 'ADMIN_IDS', [])
                except Exception:
                    superadmin = False
                if not superadmin:
                    try:
                        cm = await context.bot.get_chat_member(int(gid), int(user_id))
                        if getattr(cm, "status", None) not in {"administrator", "creator"}:
                            await query.answer("Access denied")
                            return
                    except Exception:
                        await query.answer("Access denied")
                        return
                context.user_data["target_group"] = gid
                title = (await self.db_manager.get_group(gid) or {}).get(
                    "title"
                ) or str(gid)
                keyboard = [
                    [
                        InlineKeyboardButton(
                            "📊 Group Stats", callback_data="admin_stats"
                        ),
                        InlineKeyboardButton("🎯 Topics", callback_data="admin_topics"),
                    ],
                    [
                        InlineKeyboardButton(
                            "📋 Sessions", callback_data="admin_sessions"
                        ),
                        InlineKeyboardButton(
                            "💰 Payments", callback_data="admin_payments"
                        ),
                    ],
                    [
                        InlineKeyboardButton("🚫 Bans", callback_data="admin_bans"),
                        InlineKeyboardButton(
                            "🏆 Leaderboard", callback_data="admin_leaderboard"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅ Back", callback_data="admin_group_list"
                        ),
                        InlineKeyboardButton("❌ Exit", callback_data="admin_exit"),
                    ],
                ]
                await query.edit_message_text(
                    f"⚙ **Admin Panel for**: {title}\nSelect an option:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

            elif callback_data == "admin_group_list":
                groups = await self.db_manager.get_all_groups()
                if not groups:
                    await query.edit_message_text("⚠️ No groups registered.")
                    return
                user_id = update.effective_user.id if update.effective_user else None
                try:
                    superadmin = user_id in getattr(__import__('config'), 'ADMIN_IDS', [])
                except Exception:
                    superadmin = False
                eligible = []
                if superadmin:
                    eligible = groups
                else:
                    for g in groups:
                        gid = g.get("chat_id")
                        try:
                            cm = await context.bot.get_chat_member(int(gid), int(user_id))
                            if getattr(cm, "status", None) in {"administrator", "creator"}:
                                eligible.append(g)
                        except Exception:
                            pass
                if not eligible:
                    await query.edit_message_text("⚠️ You are not an admin of any registered group.")
                    return
                keyboard = [
                    [
                        InlineKeyboardButton(
                            g.get("title") or str(g.get("chat_id")),
                            callback_data=f"group_select:{g.get('chat_id')}",
                        )
                    ]
                    for g in eligible
                ]
                await query.edit_message_text(
                    "🧩 Select a group to manage:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                )

            elif callback_data == "admin_menu":
                # Go back to group admin panel
                gid = context.user_data.get("target_group")
                if not gid:
                    await query.answer("No group selected.")
                    return
                context.user_data.pop("awaiting_ban_days", None)
                context.user_data.pop("awaiting_autocheck", None)
                title = (await self.db_manager.get_group(gid) or {}).get(
                    "title"
                ) or str(gid)
                keyboard = [
                    [
                        InlineKeyboardButton(
                            "📊 Group Stats", callback_data="admin_stats"
                        ),
                        InlineKeyboardButton("🎯 Topics", callback_data="admin_topics"),
                    ],
                    [
                        InlineKeyboardButton(
                            "📋 Sessions", callback_data="admin_sessions"
                        ),
                        InlineKeyboardButton(
                            "💰 Payments", callback_data="admin_payments"
                        ),
                    ],
                    [
                        InlineKeyboardButton("🚫 Bans", callback_data="admin_bans"),
                        InlineKeyboardButton(
                            "🏆 Leaderboard", callback_data="admin_leaderboard"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅ Back", callback_data="admin_group_list"
                        ),
                        InlineKeyboardButton("❌ Exit", callback_data="admin_exit"),
                    ],
                ]
                await query.edit_message_text(
                    f"⚙ **Admin Panel for**: {title}\nSelect an option:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

            elif callback_data == "admin_stats":
                stats_text = await format_admin_stats(self.db_manager, chat_id)

                keyboard = [
                    [InlineKeyboardButton("🔄 Refresh", callback_data="admin_stats")],
                    [
                        InlineKeyboardButton(
                            "⬅️ Back to Menu", callback_data="admin_menu"
                        )
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"📊 **Group Statistics**\n\n{stats_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data == "admin_topics":
                topics = await self.db_manager.get_group_topics(chat_id)
                group_info = await self.db_manager.get_group(chat_id)
                signout_tid = (group_info or {}).get("signout_topic_id")
                topics_text = await format_topic_list(topics, signout_tid)

                keyboard = [
                    [
                        InlineKeyboardButton("➕ Add Topic", callback_data="add_topic"),
                        InlineKeyboardButton(
                            "✏️ Edit Topic", callback_data="edit_topic"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Back to Menu", callback_data="admin_menu"
                        )
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"📋 **Topic Management**\n\n{topics_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data == "admin_payments":
                group_info = await self.db_manager.get_group(chat_id)
                fine_amount = (
                    group_info.get("fine_amount", 5.00) if group_info else 5.00
                )
                drop_amount = (
                    group_info.get("drop_payment_amount", 6.00) if group_info else 6.00
                )
                mute_amount = None
                try:
                    val = await self.db_manager.get_config_value(f"mute_fine_amount:{chat_id}")
                    if val:
                        mute_amount = float(val)
                except Exception:
                    mute_amount = None
                if mute_amount is None:
                    try:
                        mute_amount = float(getattr(__import__('config'), 'DEFAULT_MUTE_FINE', 1.0))
                    except Exception:
                        mute_amount = 1.0

                keyboard = [
                    [
                        InlineKeyboardButton("💰 Set Fine", callback_data="set_fine"),
                        InlineKeyboardButton(
                            "🎯 Set Drop Price", callback_data="set_drop_payment"
                        ),
                    ],
                    [
                        InlineKeyboardButton("🔇 Set Mute Fine", callback_data="set_mutefine"),
                    ],
                    [
                        InlineKeyboardButton("💵 Request Payout", callback_data="payment:request_payout"),
                    ],
                    [
                        InlineKeyboardButton(
                            "📊 Payment History", callback_data="payment_history"
                        ),
                        InlineKeyboardButton(
                            "⏳ Pending Payments", callback_data="pending_payments"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Back to Menu", callback_data="admin_menu"
                        )
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                message = f"""
💳 **Payment Settings**

**Current Rates:**
• Ban Fine: ${fine_amount:.2f}
• Paid Drop: ${drop_amount:.2f}
• Mute Fine: ${mute_amount:.2f}

Select an option to manage payments:
                """

                await query.edit_message_text(
                    message, reply_markup=reply_markup, parse_mode="Markdown"
                )
            elif callback_data.startswith("balance:"):
                sub = callback_data.split(":")[1] if ":" in callback_data else ""
                if sub == "personal":
                    admin_id = update.effective_user.id
                    bal = await self.db_manager.get_admin_balance(admin_id)
                    payouts = await self.db_manager.get_payouts_for_admin(admin_id, limit=10)
                    text = (
                        f"💼 <b>Your Balance</b>\n\n"
                        f"Balance: <b>${bal:.2f}</b> USD\n"
                        f"Platform fee: {int(getattr(__import__('config'),'PLATFORM_FEE_PERCENT',0.05)*100)}% per payment\n"
                        f"Monthly subscription: ${getattr(__import__('config'),'SUBSCRIPTION_FEE_USD',10.0):.2f}\n\n"
                    )
                    if payouts:
                        text += "<b>Recent Payouts</b>\n"
                        for p in payouts:
                            txt = (
                                f"• ID {p.get('id')} - ${p.get('amount'):.2f} {p.get('currency','USDT')} - "
                                f"{p.get('status','pending').upper()}"
                            )
                            tx = p.get('tx_id')
                            if tx:
                                txt += f" (tx: {tx})"
                            text += txt + "\n"
                    kb = [
                        [InlineKeyboardButton("➕ Add Funds", callback_data="payment:add_funds")],
                        [InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")],
                    ]
                    await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(kb))
                elif sub == "selectgroup":
                    user_id = update.effective_user.id
                    groups = await self.db_manager.get_all_groups()
                    eligible = []
                    for g in groups:
                        gid = g.get("chat_id")
                        try:
                            cm = await context.bot.get_chat_member(int(gid), int(user_id))
                            if getattr(cm, "status", None) in {"administrator", "creator"}:
                                eligible.append(g)
                        except Exception:
                            pass
                    rows = []
                    for g in eligible[:10]:
                        gid = g.get("chat_id")
                        title = g.get("title") or str(gid)
                        rows.append([InlineKeyboardButton(title, callback_data=f"balance:group:{gid}")])
                    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="admin_menu")])
                    await query.edit_message_text("👥 Select group:", reply_markup=InlineKeyboardMarkup(rows))
                elif callback_data.startswith("balance:group:"):
                    try:
                        gid = int(callback_data.split(":")[2])
                    except Exception:
                        gid = None
                    if not gid:
                        await query.answer("Invalid group")
                        return
                    gb = await self.db_manager.get_group_balance(gid)
                    finance_admin = await self.db_manager.get_group_finance_admin(gid)
                    if finance_admin is None:
                        try:
                            admins = await context.bot.get_chat_administrators(gid)
                            owner = None
                            for a in admins:
                                if getattr(a, "status", "") == "creator":
                                    owner = a.user.id
                                    break
                            if owner:
                                await self.db_manager.set_group_finance_admin(gid, int(owner))
                                finance_admin = int(owner)
                        except Exception:
                            pass
                    is_finance = (finance_admin == (update.effective_user.id if update.effective_user else None))
                    title = (await self.db_manager.get_group(gid) or {}).get("title") or str(gid)
                    text = (
                        f"🏦 <b>{title}</b>\n\n"
                        f"Group balance: <b>${gb:.2f}</b> USD\n"
                    )
                    kb = []
                    kb.append([InlineKeyboardButton("➕ Add Funds", callback_data="balance:addgroupfunds")])
                    if is_finance:
                        kb.append([InlineKeyboardButton("🔁 Transfer to Personal", callback_data="balance:transfer_to_personal")])
                        kb.append([InlineKeyboardButton("💸 Request Payout", callback_data="balance:request_payout")])
                    kb.append([InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")])
                    context.user_data["pay_group_id"] = gid
                    await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(kb))
                elif sub == "addgroupfunds":
                    context.user_data["awaiting_group_addfunds_amount"] = True
                    await query.edit_message_text("Enter amount in USD for group funds (e.g., 10.00)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")]]))
                elif sub == "transfer_to_personal":
                    gid = context.user_data.get("pay_group_id")
                    fa = await self.db_manager.get_group_finance_admin(int(gid)) if gid else None
                    if not gid or (fa != (update.effective_user.id if update.effective_user else None)):
                        await query.answer("❌ Not authorized")
                        return
                    context.user_data["awaiting_group_transfer_amount"] = True
                    gb = await self.db_manager.get_group_balance(int(gid))
                    await query.edit_message_text(f"Enter amount in USD to transfer to personal balance. Available: ${gb:.2f}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")]]))
                elif sub == "groupfunds" and callback_data.endswith(":usebalance"):
                    try:
                        gid = int(context.user_data.get("pay_group_id"))
                    except Exception:
                        gid = None
                    amt = context.user_data.pop("addfunds_amount", None)
                    admin_id = update.effective_user.id if update.effective_user else None
                    if not gid or not admin_id or not amt or amt <= 0:
                        await query.answer("❌ Invalid transfer")
                        return
                    ok = await self.db_manager.transfer_admin_to_group(int(admin_id), int(gid), float(amt))
                    if not ok:
                        await query.edit_message_text("❌ Transfer failed. Check your personal balance.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")]]))
                        return
                    new_gb = await self.db_manager.get_group_balance(int(gid))
                    await query.edit_message_text(
                        f"✅ Transferred ${float(amt):.2f} to group. New balance: ${new_gb:.2f}",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")]]),
                    )
                elif sub == "request_payout":
                    context.user_data["awaiting_group_payout_amount"] = True
                    gid = context.user_data.get("pay_group_id")
                    gb = await self.db_manager.get_group_balance(int(gid)) if gid else 0.0
                    await query.edit_message_text(f"💵 Enter payout amount in USD:\n\nGroup balance: ${gb:.2f}\nMinimum: $1.00\nExample: 10.00", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")]]))
                else:
                    await query.answer("Unsupported balance action")
            elif callback_data == "admin_exit":
                # Clear admin DM context and close menu
                for k in [
                    "target_group",
                    "awaiting_ban_days",
                    "awaiting_autocheck",
                    "awaiting_set_fine",
                    "awaiting_set_drop",
                    "awaiting_set_mutefine",
                    "awaiting_group_addfunds_amount",
                    "awaiting_group_payout_amount",
                ]:
                    context.user_data.pop(k, None)
                await query.edit_message_text("👋 Exited admin panel.")
            elif callback_data.startswith("payout_network:"):
                net = callback_data.split(":")[1]
                context.user_data["payout_network"] = net
                context.user_data["awaiting_payout_wallet"] = True
                await query.edit_message_text("👛 Enter your USDT wallet address for the selected network:")
            elif callback_data == "payout_confirm":
                try:
                    admin_id = update.effective_user.id
                    amount = context.user_data.pop("payout_amount", None)
                    wallet = context.user_data.pop("payout_wallet", None)
                    network = context.user_data.pop("payout_network", None)
                    context.user_data.pop("awaiting_payout_network", None)
                    if not amount or not wallet or not network:
                        await query.answer("❌ Missing payout details. Start again with /requestpayout.")
                        return
                    gid = context.user_data.get("pay_group_id")
                    if gid:
                        fa = await self.db_manager.get_group_finance_admin(int(gid))
                        if fa != admin_id:
                            await query.answer("❌ Not authorized for this group")
                            return
                    pid = await self.db_manager.create_payout_request(admin_id, amount, wallet, "USDT", network, chat_id=(int(gid) if gid else None))
                    await query.edit_message_text(f"✅ Payout request submitted. ID: {pid}. Status: PENDING.")
                    try:
                        creator_id = getattr(__import__('config'), "CREATOR_ID", 0)
                        if creator_id:
                            await safe_send_dm(
                                context.bot,
                                creator_id,
                                (
                                    f"🆕 Payout request ID {pid}\n"
                                    f"Admin: {admin_id}\nAmount: ${amount:.2f} USDT\nNetwork: {network.upper()}\nWallet: {wallet}\n"
                                    + (f"Group: {int(gid)}\n" if gid else "")
                                    + "Approve with /approvepayout"
                                ),
                            )
                    except Exception:
                        pass
                except Exception:
                    await query.answer("❌ Error submitting payout request.")
            elif callback_data == "payout_cancel":
                context.user_data.pop("payout_amount", None)
                context.user_data.pop("payout_wallet", None)
                context.user_data.pop("payout_network", None)
                context.user_data.pop("awaiting_payout_network", None)
                await query.edit_message_text("❌ Payout request cancelled.")
            elif callback_data == "set_fine":
                context.user_data["awaiting_set_fine"] = True
                await query.edit_message_text(
                    "Enter new fine amount in USD (e.g., 6.00)"
                )
            elif callback_data == "set_drop_payment":
                context.user_data["awaiting_set_drop"] = True
                await query.edit_message_text(
                    "Enter new paid drop amount in USD (e.g., 6.00)"
                )
            elif callback_data == "set_mutefine":
                context.user_data["awaiting_set_mutefine"] = True
                await query.edit_message_text(
                    "Enter new mute fine amount in USD (e.g., 1.00)"
                )
            elif callback_data == "pending_payments":
                gid = context.user_data.get("target_group") or update.effective_chat.id
                try:
                    async with __import__('aiosqlite').connect(self.db_manager.db_path) as db:
                        db.row_factory = __import__('aiosqlite').Row
                        async with db.execute(
                            "SELECT * FROM payments WHERE status='pending' AND chat_id = ? ORDER BY created_at DESC",
                            (gid,),
                        ) as cursor:
                            rows = [dict(row) for row in await cursor.fetchall()]
                except Exception:
                    rows = []
                if not rows:
                    await query.edit_message_text("No pending payments.")
                else:
                    lines = ["⏳ Pending payments:"]
                    for r in rows[:25]:
                        pid = r.get('id')
                        inv = r.get('invoice_id') or pid
                        amt = float(r.get('amount') or 0)
                        cur = r.get('currency') or 'USD'
                        gw = r.get('gateway')
                        lines.append(
                            f"- ID: {pid} | Invoice: {inv} | ${amt:.2f} {cur} | {gw}"
                        )
                    await query.edit_message_text(
                        "\n".join(lines)[:4000],
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "⬅️ Back", callback_data="admin_payments"
                                    )
                                ]
                            ]
                        ),
                    )
            elif callback_data == "payment_history":
                gid = context.user_data.get("target_group") or update.effective_chat.id
                rows = await self.db_manager.get_payment_history(gid, limit=25)
                if not rows:
                    await query.edit_message_text("No payment history.")
                else:
                    lines = ["📊 Payment history:"]
                    for r in rows:
                        pid = r.get('id')
                        inv = r.get('invoice_id') or pid
                        amt = float(r.get('amount') or 0)
                        cur = r.get('currency') or 'USD'
                        gw = r.get('gateway')
                        st = r.get('status')
                        lines.append(
                            f"- ID: {pid} | Invoice: {inv} | ${amt:.2f} {cur} | {gw} | {st}"
                        )
                    await query.edit_message_text(
                        "\n".join(lines)[:4000],
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "⬅️ Back", callback_data="admin_payments"
                                    )
                                ]
                            ]
                        ),
                    )
            elif callback_data.startswith("payout_check:"):
                try:
                    pid = int(callback_data.split(":")[1])
                except Exception:
                    pid = None
                if not pid:
                    await query.edit_message_text("❌ Invalid payout reference.")
                    return
                try:
                    res = await self.payment_service.check_payout_status(pid)
                except Exception:
                    res = {"success": False, "error": "check_failed"}
                if not res.get("success"):
                    await query.edit_message_text(f"❌ Error: {res.get('error','unknown')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="admin_payments")]]))
                    return
                st = res.get("status", "unknown")
                kb = [[InlineKeyboardButton("⬅️ Back", callback_data="admin_payments")]]
                await query.edit_message_text(f"📤 Payout #{pid} status: {st}", reply_markup=InlineKeyboardMarkup(kb))
            elif callback_data == "admin_sessions":
                context.user_data.pop("awaiting_ban_days", None)
                context.user_data.pop("awaiting_autocheck", None)
                keyboard = [
                    [
                        InlineKeyboardButton(
                            "📊 Summary", callback_data="session_summary"
                        ),
                        InlineKeyboardButton("🧾 Audit", callback_data="session_audit"),
                    ],
                    [
                        InlineKeyboardButton(
                            "📜 Droplist", callback_data="session_droplist"
                        ),
                        InlineKeyboardButton(
                            "❌ Defaulters", callback_data="session_defaulters"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "🚫 Ban Defaulters", callback_data="session_bandefaulters"
                        ),
                        InlineKeyboardButton(
                            "🕵 Auto Check", callback_data="session_autocheck"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "🔁 Reset Data", callback_data="session_resetdata"
                        ),
                        InlineKeyboardButton("📈 Stats", callback_data="session_stats"),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Back to Menu", callback_data="admin_menu"
                        )
                    ],
                ]
                await query.edit_message_text(
                    "📋 **Session Tools**\n\nChoose an action:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

            elif callback_data == "admin_bans":
                active_bans = await self.db_manager.get_active_bans(chat_id)

                keyboard = [
                    [
                        InlineKeyboardButton(
                            "📋 Active Bans", callback_data="view_active_bans"
                        ),
                        InlineKeyboardButton(
                            "📊 Ban History", callback_data="ban_history"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Back to Menu", callback_data="admin_menu"
                        )
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                message = f"""
🚫 **Ban Management**

**Active Bans:** {len(active_bans)}
**Recent Appeals:** {await self._count_recent_appeals(chat_id)}

Select an option to manage bans:
                """

                await query.edit_message_text(
                    message, reply_markup=reply_markup, parse_mode="Markdown"
                )
            elif callback_data == "view_active_bans":
                gid = context.user_data.get("target_group") or update.effective_chat.id
                rows = await self.db_manager.get_active_bans(gid)
                if not rows:
                    await query.edit_message_text("No active bans.")
                else:
                    lines = ["🚫 Active bans:"]
                    for r in rows[:50]:
                        lines.append(
                            f"- @{r.get('tg_username') or r.get('tg_id')} | {r.get('reason')}"
                        )
                    await query.edit_message_text(
                        "\n".join(lines)[:4000],
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "⬅️ Back", callback_data="admin_bans"
                                    )
                                ]
                            ]
                        ),
                    )
            elif callback_data == "ban_history":
                gid = context.user_data.get("target_group") or update.effective_chat.id
                rows = await self.db_manager.get_ban_history(gid, limit=50)
                if not rows:
                    await query.edit_message_text("No ban history.")
                else:
                    lines = ["🧾 Ban history:"]
                    for r in rows:
                        lines.append(
                            f"- @{r.get('tg_username') or r.get('tg_id')} | {r.get('reason')} | {str(r.get('timestamp') or '')[:16]}"
                        )
                    await query.edit_message_text(
                        "\n".join(lines)[:4000],
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "⬅️ Back", callback_data="admin_bans"
                                    )
                                ]
                            ]
                        ),
                    )
            elif callback_data == "admin_leaderboard":
                gid = context.user_data.get("target_group") or update.effective_chat.id
                from ..services.reputation_service import ReputationService

                rep = ReputationService(self.db_manager)
                lb = await rep.get_group_leaderboard(gid)
                from ..utils.formatters import format_leaderboard

                text = format_leaderboard(lb)
                await query.edit_message_text(
                    text,
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("⬅️ Back", callback_data="admin_menu")]]
                    ),
                    parse_mode="Markdown",
                )

        except Exception as e:
            logger.error(f"Error in _handle_admin_callback: {e}")
            await query.answer("❌ Error processing admin request.")

    async def _handle_session_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle session-related callbacks."""
        try:
            query = update.callback_query
            chat_id = context.user_data.get("target_group") or update.effective_chat.id
            if callback_data not in ("session_bandefaulters", "session_autocheck"):
                context.user_data.pop("awaiting_ban_days", None)
                context.user_data.pop("awaiting_autocheck", None)

            if callback_data == "start_session":
                topic_id = getattr(update.effective_message, "message_thread_id", None)
                title = getattr(update.effective_chat, "title", None) or ""
                success = await self.session_service.start_session(
                    chat_id, title, topic_id
                )
                if success:
                    await query.edit_message_text(
                        "✅ **Session Started**\n\nUsers can now drop their links!",
                        parse_mode="Markdown",
                    )
                else:
                    await query.answer("❌ Failed to start session.")

            elif callback_data == "end_session":
                topic_id = getattr(update.effective_message, "message_thread_id", None)
                session = await self.session_service.get_active_session(
                    chat_id, topic_id
                )
                if not session:
                    await query.answer("⚠️ No active session.")
                else:
                    sid = (
                        session.id
                        if hasattr(session, "id")
                        else (session.get("id") if isinstance(session, dict) else None)
                    )
                    if sid:
                        await self.session_service.end_session(sid, chat_id)
                        await self.db_manager.set_session_signout_active(
                            sid, chat_id, True
                        )
                        await query.edit_message_text(
                            "🔚 **Session Ended**\n\nSignout period started.",
                            parse_mode="Markdown",
                        )
                    else:
                        await query.answer("❌ Failed to determine session id.")

            elif callback_data == "session_summary":
                session_id = None
                session = await self.session_service.get_active_session(chat_id)
                if not session:
                    if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                        session = await self.db_manager.get_last_concluded_session_obj(
                            chat_id
                        )
                    else:
                        session_id = await self.db_manager.get_last_concluded_session(
                            chat_id
                        )
                if not session and not session_id:
                    await query.edit_message_text("⚠️ No session found.")
                    return
                if session and hasattr(session, "id"):
                    session_id = session.id
                drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
                total = len(drops)
                accepted = await self.db_manager.get_accepted_count_by_session(
                    session_id, chat_id
                )
                defaulters = max(0, total - accepted)
                msg = f"📊 Session Summary\nSession ID: {session_id}\nTotal Drops: {total}\nAccepted / Done: {accepted}\nDefaulters: {defaulters}"
                await query.edit_message_text(
                    msg,
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "⬅️ Back", callback_data="admin_sessions"
                                )
                            ]
                        ]
                    ),
                )

            elif callback_data == "session_audit":
                session_id = None
                session = await self.session_service.get_active_session(chat_id)
                if not session:
                    if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                        session = await self.db_manager.get_last_concluded_session_obj(
                            chat_id
                        )
                    else:
                        session_id = await self.db_manager.get_last_concluded_session(
                            chat_id
                        )
                if not session and not session_id:
                    await query.edit_message_text("⚠️ No session found.")
                    return
                if session and hasattr(session, "id"):
                    session_id = session.id
                drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
                droppers_ids = {d.get("tg_id") for d in drops}
                signouts = await self.db_manager.get_session_signouts(
                    session_id, chat_id
                )
                signout_ids = {s.get("tg_id") for s in signouts}
                defaulters = droppers_ids - signout_ids
                lines = [
                    f"🧾 Audit Report (session {session_id}):",
                    "\nSigned-out users:",
                ]
                if signouts:
                    for s in signouts:
                        uname = s.get("tg_username") or str(s.get("tg_id"))
                        lines.append(f"- @{uname}")
                else:
                    lines.append("- None")
                lines.append("\nDefaulters:")
                if defaulters:
                    for d in drops:
                        if d.get("tg_id") in defaulters:
                            uname = d.get("tg_username") or str(d.get("tg_id"))
                            lines.append(f"- @{uname}")
                else:
                    lines.append("- None")
                await query.edit_message_text(
                    "\n".join(lines)[:4000],
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "⬅️ Back", callback_data="admin_sessions"
                                )
                            ]
                        ]
                    ),
                )

            elif callback_data == "session_droplist":
                session_id = None
                session = await self.session_service.get_active_session(chat_id)
                if not session:
                    if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                        session = await self.db_manager.get_last_concluded_session_obj(
                            chat_id
                        )
                    else:
                        session_id = await self.db_manager.get_last_concluded_session(
                            chat_id
                        )
                if not session and not session_id:
                    await query.edit_message_text("⚠️ No session found.")
                    return
                if session and hasattr(session, "id"):
                    session_id = session.id
                drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
                if not drops:
                    await query.edit_message_text(
                        "No drops found.",
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "⬅️ Back", callback_data="admin_sessions"
                                    )
                                ]
                            ]
                        ),
                    )
                    return
                text = "📋 Droplist:\n\n" + "\n".join(
                    [f"- @{d.get('tg_username') or d.get('tg_id')}" for d in drops]
                )
                await query.edit_message_text(
                    text[:4000],
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "⬅️ Back", callback_data="admin_sessions"
                                )
                            ]
                        ]
                    ),
                )

            elif callback_data == "session_defaulters":
                sess, label = await self.session_service.get_relevant_session(chat_id)
                if not sess:
                    await query.edit_message_text("⚠️ No session context found.")
                    return
                sid = sess.id if hasattr(sess, "id") else sess
                defaulters = await self.session_service.get_session_defaulters(chat_id, sid)
                if not defaulters:
                    await query.edit_message_text(
                        f"✅ No defaulters for {label or 'session'}.",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("⬅️ Back", callback_data="admin_sessions")]]
                        ),
                    )
                    return
                lines = [f"❌ Defaulters ({label or 'session'}):", ""]
                for d in defaulters[:50]:
                    uname = d.get("username") or str(d.get("user_id"))
                    lines.append(f"• @{uname}")
                kb = [
                    [InlineKeyboardButton("🚫 Ban Defaulters", callback_data="session_bandefaulters")],
                    [InlineKeyboardButton("⬅️ Back", callback_data="admin_sessions")],
                ]
                await query.edit_message_text(
                    "\n".join(lines)[:4000],
                    reply_markup=InlineKeyboardMarkup(kb),
                )

            elif callback_data == "session_bandefaulters":
                context.user_data["awaiting_ban_days"] = True
                await query.edit_message_text(
                    "⏳ Enter number of days to ban defaulters (e.g. 3)."
                )

            elif callback_data == "session_autocheck":
                context.user_data["awaiting_autocheck"] = True
                await query.edit_message_text(
                    "📋 Paste the X comment section text (copied from browser):"
                )

            elif callback_data == "session_resetdata":
                keyboard = [
                    [
                        InlineKeyboardButton("Yes", callback_data="confirm_reset:yes"),
                        InlineKeyboardButton("No", callback_data="confirm_reset:no"),
                    ]
                ]
                await query.edit_message_text(
                    "Are you sure you want to reset session data?",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                )

            elif callback_data.startswith("confirm_reset:"):
                choice = callback_data.split(":")[1]
                if choice == "no":
                    await self._handle_session_callback(update, context, "admin_sessions")
                    return
                # yes: clear ALL group drops/signouts across all sessions
                try:
                    await self.db_manager.delete_reactions_by_chat(chat_id)
                    await self.db_manager.delete_drops_by_chat(chat_id)
                    await self.db_manager.delete_signouts_by_chat(chat_id)
                    await query.edit_message_text(
                        "✅ Cleared all group drops and signouts.",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("⬅️ Back", callback_data="admin_sessions")]]
                        ),
                    )
                except Exception:
                    await query.edit_message_text(
                        "❌ Error clearing group data.",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("⬅️ Back", callback_data="admin_sessions")]]
                        ),
                    )

            elif callback_data == "session_stats":
                await query.edit_message_text(
                    "📈 Stats view coming soon.",
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "⬅️ Back", callback_data="admin_sessions"
                                )
                            ]
                        ]
                    ),
                )

        except Exception as e:
            logger.error(f"Error in _handle_session_callback: {e}")
            await query.answer("❌ Error processing session request.")

    async def _handle_user_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle user-related callbacks."""
        try:
            query = update.callback_query
            chat_id = update.effective_chat.id
            user_id = update.effective_user.id if update.effective_user else None

            if callback_data == "user_stats":
                from ..services.reputation_service import ReputationService

                reputation_service = ReputationService(self.db_manager)

                user_stats = await reputation_service.get_user_reputation(
                    chat_id, user_id
                )
                if user_stats:
                    eu = update.effective_user
                    if eu and getattr(eu, "username", None):
                        user_stats["username"] = eu.username
                    elif eu:
                        first = getattr(eu, "first_name", "") or ""
                        last = getattr(eu, "last_name", "") or ""
                        name = (first + (" " + last if last else "")).strip()
                        if name:
                            user_stats["username"] = name
                stats_text = (
                    format_user_stats(user_stats)
                    if user_stats
                    else "No data available yet."
                )

                # Show leaderboard button only to admins
                try:
                    from ..utils.admin_check import is_admin

                    show_leaderboard = await is_admin(user_id, chat_id, context)
                except Exception:
                    show_leaderboard = False

                buttons = []
                if show_leaderboard:
                    buttons.append(
                        InlineKeyboardButton(
                            "🏆 Leaderboard", callback_data="user_leaderboard"
                        )
                    )
                buttons.append(
                    InlineKeyboardButton("📈 History", callback_data="user_history")
                )

                keyboard = [
                    buttons,
                    [InlineKeyboardButton("🔄 Refresh", callback_data="user_stats")],
                    [InlineKeyboardButton("⬅️ Back", callback_data="show_manual")],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"📊 **Your Statistics**\n\n{stats_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data == "user_leaderboard":
                # Only allow admins to view the group leaderboard via this callback
                try:
                    from ..utils.admin_check import admin_only

                    if not await admin_only(update, context):
                        return
                except Exception:
                    # If admin check fails unexpectedly, deny access
                    try:
                        await update.callback_query.answer(
                            "🚫 Access denied.", show_alert=True
                        )
                    except Exception:
                        pass
                    return
                from ..services.reputation_service import ReputationService
                from ..utils.formatters import format_leaderboard

                reputation_service = ReputationService(self.db_manager)
                leaderboard = await reputation_service.get_group_leaderboard(chat_id)
                leaderboard_text = (
                    format_leaderboard(leaderboard)
                    if leaderboard
                    else "No leaderboard data yet."
                )

                keyboard = [
                    [
                        InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                        InlineKeyboardButton(
                            "🔄 Refresh", callback_data="user_leaderboard"
                        ),
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"🏆 **Leaderboard**\n\n{leaderboard_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data == "user_history":
                drops = await self.db_manager.get_user_drops_scoped(
                    chat_id, user_id, limit=5
                )

                if drops:
                    history_text = ""
                    for i, drop in enumerate(drops, 1):
                        status_emoji = (
                            "✅" if int(drop.get("accepted") or 0) == 1 else "⏳"
                        )
                        handle = (
                            drop.get("x_username")
                            or drop.get("tg_username")
                            or str(drop.get("tg_id") or "")
                        )
                        ts = str(drop.get("timestamp") or "")
                        date_str = ts[:10] if ts else ""
                        history_text += f"{i}. {status_emoji} {handle} - {date_str}\n"
                else:
                    history_text = "No drops recorded yet."

                keyboard = [
                    [InlineKeyboardButton("📊 My Stats", callback_data="user_stats")],
                    [InlineKeyboardButton("🔄 Refresh", callback_data="user_history")],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"📈 **Your Recent Activity**\n\n{history_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data == "refresh_drops":
                drops = await self.db_manager.get_user_drops_scoped(
                    chat_id, user_id, limit=10
                )
                if not drops:
                    await query.edit_message_text(
                        "📋 **Your Drops**\n\nYou haven't dropped any links yet.\nShare your X/Twitter links to get started!",
                        parse_mode="Markdown",
                    )
                    return
                message = "📋 **Your Recent Drops**\n\n"
                for i, drop in enumerate(drops, 1):
                    status_emoji = "✅" if int(drop.get("accepted") or 0) == 1 else "⏳"
                    handle = drop.get("x_username") or "Unknown"
                    ts = str(drop.get("timestamp") or "")
                    date_str = ts[:10] if ts else ""
                    message += f"{i}. {status_emoji} **{handle}**\n"
                    message += f"   🔗 [Link]({drop.get('link')})\n"
                    if date_str:
                        message += f"   📅 {date_str}\n"
                    message += f"   ⚡ Reactions: {int(drop.get('reaction_count') or 0)}\n\n"
                keyboard = [
                    [InlineKeyboardButton("📊 Stats", callback_data="user_stats"), InlineKeyboardButton("🔄 Refresh", callback_data="refresh_drops")]
                ]
                await query.edit_message_text(
                    message,
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

        except Exception as e:
            logger.error(f"Error in _handle_user_callback: {e}")
            await query.answer("❌ Error processing user request.")

    async def _handle_payment_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle payment-related callbacks."""
        try:
            query = update.callback_query

            if callback_data.startswith("pay_fine_"):
                # Extract gateway and ban_id from callback data
                parts = callback_data.split("_")
                gateway = parts[2]
                ban_id = int(parts[3])

                await self.ban_handlers.process_fine_payment(
                    update, context, ban_id, gateway
                )

            elif callback_data.startswith("buy_drop"):
                # Handle paid drop purchase
                chat_id = update.effective_chat.id
                topic_id = None

                if "_" in callback_data and len(callback_data.split("_")) > 2:
                    topic_id = int(callback_data.split("_")[2])

                group_info = await self.db_manager.get_group(chat_id)
                drop_amount = (
                    group_info.get("drop_payment_amount", 6.00) if group_info else 6.00
                )

                keyboard = [
                    [
                        InlineKeyboardButton(
                            "💰 Heleket",
                            callback_data=f"pay_drop_heleket_{topic_id or 0}",
                        ),
                    ],
                    [InlineKeyboardButton("❌ Cancel", callback_data="cancel_payment")],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"💰 **Purchase Drop Permission**\n\n"
                    f"Price: ${drop_amount:.2f}\n"
                    f"Choose payment method:",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

            elif callback_data.startswith("pay_drop_"):
                # Process drop payment
                parts = callback_data.split("_")
                gateway = parts[2]
                topic_id = int(parts[3]) if parts[3] != "0" else None

                await self._process_drop_payment(update, context, gateway, topic_id)

            elif callback_data.startswith("pay_addfunds_"):
                parts = callback_data.split("_")
                gateway = parts[2]
                admin_id = update.effective_user.id
                amt = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
                payment_result = await self.payment_service.create_payment(
                    user_id=admin_id,
                    amount=amt,
                    gateway=gateway,
                    purpose="add_funds",
                    chat_id=update.effective_chat.id,
                )
                if payment_result.get("success"):
                    keyboard = [
                        [InlineKeyboardButton("💳 Pay Now", url=payment_result["payment_url"])],
                        [
                            InlineKeyboardButton(
                                "🔄 Check Status",
                                callback_data=f"check_payment_{payment_result['payment_id']}",
                            ),
                            InlineKeyboardButton("❌ Cancel", callback_data="cancel_payment"),
                        ],
                    ]
                    await query.edit_message_text(
                        f"➕ Add Funds\n\nAmount: ${amt:.2f}\nGateway: {gateway.title()}\n\nOpen the payment link to complete.",
                        reply_markup=InlineKeyboardMarkup(keyboard),
                        parse_mode="Markdown",
                    )
                else:
                    err = payment_result.get("error", "Payment error")
                    used_id = payment_result.get("used_shop_id")
                    suffix = f"\nUsing merchant ID: {str(used_id)[:8]}…" if used_id else ""
                    hint = "\n\nTip: Verify `HELEKET_API_KEY` and `HELEKET_SHOP_ID`/`HELEKET_MERCHANT_ID` are correct. Optionally set `HELEKET_SIGN_MODE` (e.g., `b64_plus_key`, `key_plus_b64`, `raw_plus_key`)." if "Invalid Sign" in str(err) else ""
                    keyboard = [
                        [InlineKeyboardButton("⬅️ Back", callback_data="payment:add_funds")],
                    ]
                    await query.edit_message_text(
                        f"❌ **Add Funds Failed**\n\nGateway: {gateway.title()}\nReason: {err}{suffix}{hint}",
                        reply_markup=InlineKeyboardMarkup(keyboard),
                        parse_mode="Markdown",
                    )

            elif callback_data.startswith("check_payment_"):
                payment_id = callback_data.split("_")[2]

                payment_status = await self.payment_service.check_payment_status(
                    payment_id
                )

                inv = payment_status.get("invoice_id", str(payment_id))
                gw = payment_status.get("gateway", "Heleket").title()
                status = payment_status.get("status", "unknown")

                if status == "completed":
                    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="pay:pending")]]
                    await query.edit_message_text(
                        f"✅ **Payment Confirmed**\n\nInvoice: `{inv}`\nGateway: {gw}",
                        reply_markup=InlineKeyboardMarkup(keyboard),
                        parse_mode="Markdown",
                    )
                elif status == "pending":
                    keyboard = [
                        [
                            InlineKeyboardButton(
                                "🔄 Check Again",
                                callback_data=f"check_payment_{payment_id}",
                            )
                        ],
                        [InlineKeyboardButton("⬅️ Back", callback_data="pay:pending")],
                    ]
                    await query.edit_message_text(
                        f"⏳ **Payment Pending**\n\nInvoice: `{inv}`\nGateway: {gw}\n\nIf you paid less than the full amount, complete the remaining and check again.",
                        reply_markup=InlineKeyboardMarkup(keyboard),
                        parse_mode="Markdown",
                    )
                else:
                    keyboard = [
                        [
                            InlineKeyboardButton(
                                "🔄 Check Again",
                                callback_data=f"check_payment_{payment_id}",
                            )
                        ],
                        [InlineKeyboardButton("⬅️ Back", callback_data="pay:pending")],
                    ]
                    await query.edit_message_text(
                        f"❌ **Payment {status.title()}**\n\nInvoice: `{inv}`\nGateway: {gw}\n\nPlease try again or contact support.",
                        reply_markup=InlineKeyboardMarkup(keyboard),
                        parse_mode="Markdown",
                    )

            elif callback_data.startswith("get_payment_link_"):
                pid = callback_data.split("_")[3]
                try:
                    record = await self.db_manager.get_payment_by_identifier(pid)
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
                if url:
                    kb = [[InlineKeyboardButton("💳 Open Link", url=url)], [InlineKeyboardButton("⬅️ Back", callback_data="pay:pending")]]
                    await query.edit_message_text("🔗 Payment link recovered.", reply_markup=InlineKeyboardMarkup(kb))
                else:
                    kb = [[InlineKeyboardButton("⬅️ Back", callback_data="pay:pending")]]
                    await query.edit_message_text("❌ Payment link not available.", reply_markup=InlineKeyboardMarkup(kb))

            elif callback_data == "payment:request_payout":
                from ..utils.admin_check import admin_only
                if not await admin_only(update, context):
                    await query.answer("Admin only")
                    return
                context.user_data["awaiting_payout_amount"] = True
                admin_id = update.effective_user.id
                try:
                    bal = await self.db_manager.get_admin_balance(admin_id)
                except Exception:
                    bal = 0.0
                await query.edit_message_text(
                    f"💵 Enter payout amount in USD:\n\nBalance: ${bal:.2f}\nMinimum: $1.00\nExample: 10.00"
                )

            elif callback_data == "payment:add_funds":
                from ..utils.admin_check import admin_only
                if not await admin_only(update, context):
                    await query.answer("Admin only")
                    return
                amt = getattr(__import__('config'), 'SUBSCRIPTION_FEE_USD', 10.0)
                keyboard = [
                    [InlineKeyboardButton("➕ Heleket", callback_data="pay:gateway:addfunds:heleket")],
                    [InlineKeyboardButton("⬅️ Back", callback_data="admin_payments")],
                ]
                await query.edit_message_text(
                    f"➕ Add Funds\n\nAmount: ${amt:.2f} USD\n\nSelect payment method:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                )

        except Exception as e:
            logger.error(f"Error in _handle_payment_callback: {e}")
            await query.answer("❌ Error processing payment request.")

    async def _handle_ban_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle ban-related callbacks."""
        try:
            query = update.callback_query

            if callback_data == "appeal_ban":
                await self.ban_handlers.handle_ban_appeal(update, context)

            elif callback_data.startswith("ban_details_"):
                ban_id = int(callback_data.split("_")[2])
                ban_info = await self.db_manager.get_ban(ban_id)

                if ban_info:
                    message = f"""
🚫 **Ban Details**

**Reason:** {ban_info['reason']}
**Date:** {ban_info['created_at'][:10]}
**Type:** {'Temporary' if ban_info.get('expires_at') else 'Permanent'}
**Status:** {ban_info['status'].title()}
                    """

                    keyboard = [
                        [
                            InlineKeyboardButton(
                                "💰 Pay Fine", callback_data="appeal_ban"
                            )
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)

                    await query.edit_message_text(
                        message, reply_markup=reply_markup, parse_mode="Markdown"
                    )

        except Exception as e:
            logger.error(f"Error in _handle_ban_callback: {e}")
            await query.answer("❌ Error processing ban request.")

    async def _handle_topic_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle topic-related callbacks."""
        try:
            query = update.callback_query
            chat_id = context.user_data.get("target_group") or update.effective_chat.id

            if callback_data == "add_topic":
                await query.edit_message_text(
                    "➕ **Add New Topic**\n\n"
                    "To add a topic:\n"
                    "1. Create the topic in your group\n"
                    "2. Use `/settopicmode <topic_id> <mode>`\n"
                    "3. Bot will automatically detect and configure it\n\n"
                    f"Available modes: {', '.join(TOPIC_MODES)}",
                    parse_mode="Markdown",
                )

            elif callback_data == "edit_topic":
                topics = await self.db_manager.get_group_topics(chat_id)
                if not topics:
                    await query.edit_message_text("No topics found in this group.")
                    return
                lines = ["🎯 Select a topic to manage:"]
                keyboard = []
                for t in topics[:25]:
                    tid = t.get("topic_id")
                    tname = t.get("topic_name") or f"Topic {tid}"
                    lines.append(f"• {tname} (ID: {tid})")
                    keyboard.append(
                        [
                            InlineKeyboardButton(
                                f"Manage {tid}", callback_data=f"topic_manage:{tid}"
                            )
                        ]
                    )
                keyboard.append(
                    [InlineKeyboardButton("⬅️ Back", callback_data="admin_topics")]
                )
                await query.edit_message_text(
                    "\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard)
                )

            elif callback_data.startswith("topic_manage:"):
                try:
                    topic_id = int(callback_data.split(":")[1])
                except Exception:
                    await query.answer("Invalid topic id")
                    return
                topic = await self.topic_service.get_topic(topic_id, chat_id)
                if not topic:
                    await query.answer("Topic not found")
                    return
                mode = topic.get("mode", "session")
                approved = topic.get("approved", False)
                name = topic.get("topic_name") or f"Topic {topic_id}"
                status = "Approved" if approved else "Pending"
                text = f"📌 {name} (ID: {topic_id})\nMode: {mode}\nStatus: {status}\n\nSelect an action:"
                keyboard = [
                    [
                        InlineKeyboardButton(
                            "✅ Approve", callback_data=f"topic_approve:{topic_id}"
                        ),
                        InlineKeyboardButton(
                            "🚫 Unapprove", callback_data=f"topic_unapprove:{topic_id}"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "🧭 Session Mode",
                            callback_data=f"topic_mode:{topic_id}:session",
                        ),
                        InlineKeyboardButton(
                            "🔗 Links Mode", callback_data=f"topic_set_links:{topic_id}"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "📝 Set Signout",
                            callback_data=f"topic_set_signout:{topic_id}",
                        )
                    ],
                    [InlineKeyboardButton("⬅️ Back", callback_data="edit_topic")],
                ]
                await query.edit_message_text(
                    text, reply_markup=InlineKeyboardMarkup(keyboard)
                )

            elif callback_data.startswith("topic_approve:"):
                tid = int(callback_data.split(":")[1])
                await self.topic_service.approve_topic(tid, True)
                await query.answer("Approved")
                await query.edit_message_reply_markup(
                    InlineKeyboardMarkup(
                        [[InlineKeyboardButton("⬅️ Back", callback_data="edit_topic")]]
                    )
                )

            elif callback_data.startswith("topic_unapprove:"):
                tid = int(callback_data.split(":")[1])
                await self.topic_service.approve_topic(tid, False)
                await query.answer("Unapproved")
                await query.edit_message_reply_markup(
                    InlineKeyboardMarkup(
                        [[InlineKeyboardButton("⬅️ Back", callback_data="edit_topic")]]
                    )
                )

            elif callback_data.startswith("topic_mode:"):
                parts = callback_data.split(":")
                # Patterns: topic_mode:<id>:session OR topic_mode:<id>:links:<n>
                if len(parts) >= 3:
                    tid = int(parts[1])
                    if parts[2] == "session":
                        await self.topic_service.set_topic_mode(tid, chat_id, "session")
                        await query.answer("Set to session")
                        await self._handle_topic_callback(
                            update, context, f"topic_manage:{tid}"
                        )
                    elif parts[2] == "links" and len(parts) == 4:
                        try:
                            count = int(parts[3])
                        except Exception:
                            count = DEFAULT_LINKS_COUNT
                        await self.topic_service.set_topic_mode(
                            tid, chat_id, f"links:{count}"
                        )
                        await query.answer(f"Links:{count}")
                        await self._handle_topic_callback(
                            update, context, f"topic_manage:{tid}"
                        )
                else:
                    await query.answer("Invalid mode format")

            elif callback_data.startswith("topic_set_links:"):
                tid = int(callback_data.split(":")[1])
                # Offer quick presets
                options = [5, 10, 15, 20, 30, 50]
                keyboard = [
                    [
                        InlineKeyboardButton(
                            f"{n} links", callback_data=f"topic_mode:{tid}:links:{n}"
                        )
                        for n in options[:3]
                    ],
                    [
                        InlineKeyboardButton(
                            f"{n} links", callback_data=f"topic_mode:{tid}:links:{n}"
                        )
                        for n in options[3:]
                    ],
                ]
                keyboard.append(
                    [
                        InlineKeyboardButton(
                            "⬅️ Back", callback_data=f"topic_manage:{tid}"
                        )
                    ]
                )
                await query.edit_message_text(
                    "Select required reactions before drop:",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                )

            elif callback_data.startswith("topic_set_signout:"):
                tid = int(callback_data.split(":")[1])
                await self.db_manager.set_signout_topic(chat_id, tid)
                await query.answer("Signout set")
                await self._handle_topic_callback(
                    update, context, f"topic_manage:{tid}"
                )

            elif callback_data == "refresh_topics":
                topics = await self.db_manager.get_group_topics(chat_id)
                topics_text = await format_topic_list(topics)

                keyboard = [
                    [
                        InlineKeyboardButton("➕ Add Topic", callback_data="add_topic"),
                        InlineKeyboardButton(
                            "✏️ Edit Topic", callback_data="edit_topic"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "🔄 Refresh", callback_data="refresh_topics"
                        )
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                await query.edit_message_text(
                    f"📋 **Topic Management**\n\n{topics_text}",
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )

        except Exception as e:
            logger.error(f"Error in _handle_topic_callback: {e}")
            await query.answer("❌ Error processing topic request.")

    async def _handle_general_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, callback_data: str
    ) -> None:
        """Handle general callbacks."""
        try:
            query = update.callback_query

            if callback_data == "cancel_payment":
                await query.edit_message_text(
                    "❌ **Payment Cancelled**\n\nYou can start a new payment anytime.",
                    parse_mode="Markdown",
                )

            elif callback_data == "show_manual":
                chat_id = update.effective_chat.id
                group_info = await self.db_manager.get_group(chat_id)
                group_mode = (
                    group_info.get("mode", "session") if group_info else "session"
                )

                manual_text = f"""
📖 **User Manual**

**Current Mode:** {group_mode.title()}

**Basic Commands:**
• /points — View your reputation points
• /drops — See your recent drops
• /myxid — View your current/pending X handle
• /changexid @handle — Request to change your X/Twitter handle
• /rules — Engagement rules

**How to Engage:**
"""

                if group_mode == "session":
                    manual_text += """
**Session Mode:**
1. Wait for admin to start a session
2. Drop your X/Twitter link when session is active
3. Engage with others' content (like, retweet, comment)
4. Sign out in the designated signout topic when done
5. Earn points based on your engagement quality

**Session Commands:**
• Drop format: Just paste your X/Twitter link
• Signout: Type "Done" in signout topic
"""
                elif isinstance(group_mode, str) and (group_mode.startswith("links") or ":" in str(group_mode)):
                    try:
                        parts = str(group_mode).split(":")
                        reactions_needed = int(parts[1]) if len(parts) > 1 else 20
                    except Exception:
                        reactions_needed = 20
                    manual_text += f"""
**Reaction Mode ({reactions_needed} reactions):**
1. Engage with {reactions_needed} posts since your last drop
2. React with emojis to show engagement
3. Once you have enough reactions, you can drop your link
4. Bot will automatically track your engagement

**Engagement Rules:**
• React to posts with genuine engagement
• No spam reactions or fake engagement
• Quality over quantity - meaningful interactions count more
"""
                elif group_mode == "paid":
                    manual_text += """
**Paid Mode:**
1. Purchase a drop slot using /buydrop
2. Choose payment method (Cryptomus or Heleket)
3. Complete payment to unlock drop permission
4. Drop your link once payment is confirmed
5. Each payment allows one drop per session

**Payment Commands:**
• /buydrop — Purchase drop permission
• /payfine — Pay to unban
• /payunmute — Pay to unmute
• /pendingpayments — Check payment status
"""

                manual_text += """

**Payments & Bans:**
• If banned, use /payfine to get unbanned
• If muted, use /payunmute to restore messaging
• Use payment buttons in DM to complete transactions
• Automatic unban and group invite after payment

**Tips for Success:**
• Set your Twitter handle with /xid @yourhandle
• Engage genuinely with others' content
• Follow group rules and be respectful
• Check leaderboard to track your progress

Need help? Contact group admins.
"""

                keyboard = [
                    [
                        InlineKeyboardButton("📋 Rules", callback_data="show_rules"),
                        InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                    ]
                ]
                await query.edit_message_text(
                    manual_text,
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

            elif callback_data.startswith("nreact:"):
                try:
                    drop_id_str = callback_data.split(":", 1)[1]
                    drop_id = int(drop_id_str)
                except Exception:
                    await query.answer("❌ Invalid react action")
                    return
                user_id = update.effective_user.id
                username = update.effective_user.username or ""
                rs = ReactionService(self.db_manager)
                await rs.record_reaction(drop_id, user_id, username, "✔")
                count = await rs.get_reaction_count(drop_id)
                drop = await self.db_manager.get_drop(drop_id)
                if not drop:
                    await query.answer("Updated")
                    return
                orig = query.message.text or ""
                lines = orig.split("\n")
                updated = False
                for i, line in enumerate(lines):
                    if line.strip().startswith("✅ Reactions:") or line.strip().startswith("✨ Reactions:"):
                        lines[i] = f"✨ Reactions: {count}"
                        updated = True
                        break
                if not updated:
                    lines.append("")
                    lines.append(f"✨ Reactions: {count}")
                new_text = "\n".join(lines)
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
                await query.edit_message_text(
                    new_text, reply_markup=keyboard, disable_web_page_preview=True
                )
                await query.answer("Recorded")

            elif callback_data.startswith("view_reactors:"):
                try:
                    drop_id_str = callback_data.split(":", 1)[1]
                    drop_id = int(drop_id_str)
                except Exception:
                    await query.answer("❌ Invalid request")
                    return
                rs = ReactionService(self.db_manager)
                reactors = await rs.get_reactors(drop_id, limit=50)
                if not reactors:
                    await query.answer("No reactions yet", show_alert=True)
                    return
                parts = []
                for r in reactors:
                    uname = r.get("reacted_by_tg_username")
                    uid = r.get("reacted_by_tg_id")
                    emoji = r.get("emoji") or "✔"
                    ts = r.get("reacted_at")
                    who = f"@{uname}" if uname else str(uid)
                    parts.append(f"✨ {who} — {ts}")
                text = "\n".join(parts[:50])
                await query.answer(text, show_alert=True)
            elif callback_data == "show_rules":
                rules_text = """
📋 **Engagement Rules**

**General Rules:**
1. **Genuine Engagement Only** - Real likes, retweets, and comments
2. **No Spam** - Quality interactions, not quantity spam
3. **Respect Others** - Be courteous and professional
4. **One Account** - Use only your main Twitter account
5. **Follow Instructions** - Listen to admin commands and bot messages

**Drop Guidelines:**
• Only share your own X/Twitter content
• Links must be active and accessible
• No NSFW, offensive, or inappropriate content
• No duplicate drops in the same session
• No links with tracking parameters

**Engagement Requirements:**
• Like the post genuinely
• Retweet with or without comment
• Leave meaningful comments when possible
• Engage within reasonable time frames

**Violations & Consequences:**
• Fake engagement → Warning or ban
• Spam behavior → Temporary ban
• Repeated violations → Permanent ban
• Dropping links for banned/muted owners → Removal and penalty
• Bans can be lifted by paying fines (if enabled)

**Reputation System:**
• Earn points for quality engagement and proper signout
• Lose points for violations (duplicate/multiple drops, conflicts, fake done)
• Higher reputation = better standing in community
• Check /points to see your current status

**Payment Rules (if applicable):**
• All payments are final
• Pay only through official bot payment methods
• Contact admins if payment issues occur
• Refunds only in case of technical errors

**Getting Help:**
• Use /manual for detailed instructions
                • Contact group admins for support
                • Report issues or bugs to administrators

Remember: This is about building a genuine engagement community. Play fair and help others succeed!
"""
                keyboard = [
                    [
                        InlineKeyboardButton("📖 Manual", callback_data="show_manual"),
                        InlineKeyboardButton("📊 My Stats", callback_data="user_stats"),
                    ]
                ]
                await query.edit_message_text(
                    rules_text,
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown",
                )

            elif callback_data.startswith("giveaway_group:"):
                try:
                    gid = int(callback_data.split(":")[1])
                except Exception:
                    await query.answer("❌ Invalid group")
                    return
                context.user_data["giveaway_chat_id"] = gid
                n = int(context.user_data.get("giveaway_winners") or 0)
                amt = float(context.user_data.get("giveaway_amount") or 0)
                mins = int(context.user_data.get("giveaway_duration") or 0)
                total = float(n) * float(amt)
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ Confirm Giveaway", callback_data="giveaway_confirm")],
                    [InlineKeyboardButton("❌ Cancel", callback_data="giveaway_cancel")],
                ])
                await query.edit_message_text(
                    f"🎁 <b>Confirm Giveaway</b>\n\n• Winners: <b>{n}</b>\n• Amount per user: <b>${amt:.2f}</b>\n• Duration: <b>{mins} min</b>\n• Total amount: <b>${total:.2f}</b>",
                    parse_mode="HTML",
                    reply_markup=kb,
                )

            elif callback_data == "giveaway_cancel":
                context.user_data.pop("giveaway_winners", None)
                context.user_data.pop("giveaway_amount", None)
                context.user_data.pop("giveaway_duration", None)
                context.user_data.pop("giveaway_chat_id", None)
                await query.edit_message_text("❌ Giveaway setup cancelled.")

            elif callback_data == "giveaway_confirm":
                try:
                    gid = context.user_data.get("giveaway_chat_id")
                    n = int(context.user_data.get("giveaway_winners") or 0)
                    amt = float(context.user_data.get("giveaway_amount") or 0)
                    mins = int(context.user_data.get("giveaway_duration") or 0)
                    if not gid or n <= 0 or amt <= 0 or mins <= 0:
                        await query.answer("❌ Missing giveaway details")
                        return
                    gvid = await self.db_manager.create_giveaway(gid, update.effective_user.id, n, amt, mins)
                    if not gvid:
                        await query.answer("❌ Error creating giveaway")
                        return
                    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🎉 Participate in Giveaway", callback_data=f"giveaway_join:{gvid}")]])
                    sent = await context.bot.send_message(gid, "🎉 <b>Giveaway Alert</b>\n\nTap below to participate. One tap counts once.", parse_mode="HTML", reply_markup=kb)
                    await self.db_manager.set_giveaway_message_id(gvid, sent.message_id)
                    context.job_queue.run_once(self._end_giveaway_job, when=mins * 60, data={"giveaway_id": gvid})
                    context.user_data.pop("giveaway_winners", None)
                    context.user_data.pop("giveaway_amount", None)
                    context.user_data.pop("giveaway_duration", None)
                    context.user_data.pop("giveaway_chat_id", None)
                    await query.edit_message_text("✅ Giveaway started.")
                except Exception:
                    await query.answer("❌ Error starting giveaway")

            elif callback_data.startswith("giveaway_join:"):
                try:
                    gvid = int(callback_data.split(":")[1])
                except Exception:
                    await query.answer("❌ Invalid giveaway")
                    return
                uid = update.effective_user.id
                ok = await self.db_manager.add_giveaway_participant(gvid, uid)
                if ok:
                    await query.answer("✅ Registered")
                else:
                    await query.answer("ℹ️ Already registered")

        except Exception as e:
            logger.error(f"Error in _handle_general_callback: {e}")
            await query.answer("❌ Error processing request.")

    async def _process_drop_payment(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        gateway: str,
        topic_id: Optional[int],
    ) -> None:
        """Process payment for paid drop permission."""
        try:
            query = update.callback_query
            user_id = update.effective_user.id
            chat_id = update.effective_chat.id

            group_info = await self.db_manager.get_group(chat_id)
            drop_amount = (
                group_info.get("drop_payment_amount", 6.00) if group_info else 6.00
            )

            # Create payment
            payment_result = await self.payment_service.create_payment(
                user_id=user_id,
                amount=drop_amount,
                gateway=gateway,
                purpose="drop_permission",
                chat_id=chat_id,
            )

            if payment_result.get("success"):
                payment_info = {
                    "payment_url": payment_result["payment_url"],
                    "payment_id": payment_result["payment_id"],
                }

                keyboard = [
                    [
                        InlineKeyboardButton(
                            "💳 Pay Now", url=payment_info["payment_url"]
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "🔄 Check Status",
                            callback_data=f"check_payment_{payment_info['payment_id']}",
                        ),
                        InlineKeyboardButton(
                            "❌ Cancel", callback_data="cancel_payment"
                        ),
                    ],
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                message = f"""
💰 **Drop Payment Created**

**Amount:** ${drop_amount:.2f}
**Gateway:** {gateway.title()}
**Payment ID:** {payment_info['payment_id']}

After payment, you'll receive drop permission for this session.

⏰ Payment expires in 30 minutes.
                """

                await query.edit_message_text(
                    message, reply_markup=reply_markup, parse_mode="Markdown"
                )

            else:
                await query.answer(f"❌ {payment_result['error']}")

        except Exception as e:
            logger.error(f"Error in _process_drop_payment: {e}")
            await query.answer("❌ Error creating payment.")

    async def _end_giveaway_job(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            data = context.job.data or {}
            gvid = int(data.get("giveaway_id"))
        except Exception:
            return
        try:
            info = await self.db_manager.get_giveaway(gvid)
            if not info:
                return
            chat_id = int(info.get("chat_id"))
            msg_id = info.get("message_id")
            if msg_id:
                try:
                    await context.bot.delete_message(chat_id, msg_id)
                except Exception:
                    pass
            parts = await self.db_manager.list_giveaway_participants(gvid)
            winners_count = int(info.get("winners_count") or 0)
            amount = float(info.get("amount_per_user") or 0)
            from random import sample
            exclude = set(getattr(__import__('config'), 'ADMIN_IDS', []))
            pool = [u for u in parts if u not in exclude]
            if winners_count > len(pool):
                winners_count = len(pool)
            winners = sample(pool, winners_count) if winners_count > 0 else []
            for uid in winners:
                try:
                    await self.db_manager.update_user_balance(uid, amount, reason="giveaway_win", metadata=f"giveaway:{gvid}")
                    bal = await self.db_manager.get_user_balance(uid)
                    try:
                        await safe_send_dm(context.bot, uid, f"🎁 You won ${amount:.2f} in the giveaway!\nYour balance is now ${bal:.2f}.")
                    except Exception:
                        pass
                except Exception:
                    pass
            await self.db_manager.complete_giveaway(gvid)
            winner_tags = []
            for uid in winners:
                try:
                    u = await self.db_manager.get_user_by_id(uid)
                    tag = f"@{u.get('tg_username')}" if u and u.get('tg_username') else str(uid)
                    winner_tags.append(tag)
                except Exception:
                    winner_tags.append(str(uid))
            summary = (
                f"🎉 <b>Giveaway Ended</b>\n\nParticipants: <b>{len(parts)}</b>\nWinners: <b>{len(winners)}</b>\nAmount per winner: <b>${amount:.2f}</b>\n\n" + ("\n".join([f"🏆 {t}" for t in winner_tags]) if winner_tags else "No winners")
            )
            await context.bot.send_message(chat_id, summary, parse_mode="HTML")
        except Exception:
            try:
                await self.db_manager.complete_giveaway(gvid)
            except Exception:
                pass

    async def _count_recent_appeals(self, chat_id: int) -> int:
        """Count recent ban appeals."""
        try:
            # This would count appeals in the last 24 hours
            appeals = await self.db_manager.get_recent_appeals(chat_id, hours=24)
            return len(appeals) if appeals else 0
        except Exception:
            return 0
