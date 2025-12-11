"""
Admin handlers for the engagement bot.
Provides comprehensive admin menu and management commands.
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import ContextTypes

from ..database.db_manager import DatabaseManager
from ..services.topic_service import TopicService
from ..services.session_service import SessionService
from ..payments.payment_service import PaymentService
from ..utils.constants import DEFAULT_LINKS_COUNT, MIN_LINKS_COUNT, MAX_LINKS_COUNT
from ..utils.validators import validate_amount
from ..utils.admin_check import admin_only, admin_only_dm
from ..utils.validators import validate_telegram_username
from ..utils.messaging import safe_send_dm
import config

logger = logging.getLogger(__name__)


class AdminHandlers:
    """Handles all admin-related commands and interactions."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.topic_service = TopicService(db_manager)
        self.session_service = SessionService(db_manager)
        self.payment_service = PaymentService(db_manager)

    async def _reply(self, update: Update, text: str, **kwargs) -> None:
        message = update.effective_message
        if not message:
            return
        await message.reply_text(text, **kwargs)

    async def admin_menu(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            chat = update.effective_chat
            if not chat or getattr(chat, "type", None) != "private":
                await self._reply(update, "This panel is only available in bot DM.")
                return

            user_id = update.effective_user.id if update.effective_user else None
            groups = await self.db_manager.get_all_groups()
            if not groups:
                await self._reply(update, "⚠️ No groups registered yet. Use bot in a group first.")
                return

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
                        else:
                            reg = await self.db_manager.get_group_registrar(int(gid))
                            if reg and int(reg) == int(user_id):
                                eligible.append(g)
                    except Exception:
                        pass

            if not eligible:
                await self._reply(update, "⚠️ You are not an admin of any registered group.")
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
            await self._reply(update, "🧩 Select a group to manage:", reply_markup=InlineKeyboardMarkup(keyboard))

        except Exception as e:
            logger.error(f"Error in admin_menu: {e}")
            await self._reply(update, "❌ Error loading admin menu.")


    async def balance_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only_dm(update, context):
                return
            keyboard = [
                [
                    InlineKeyboardButton("👤 Personal Balance", callback_data="balance:personal"),
                    InlineKeyboardButton("👥 Group Balance", callback_data="balance:selectgroup"),
                ],
                [InlineKeyboardButton("⬅️ Back to Menu", callback_data="admin_menu")],
            ]
            await self._reply(update, "💼 <b>Balance</b>\n\nSelect balance type:", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as e:
            logger.error(f"Error in balance_cmd: {e}")
            await self._reply(update, "❌ Error loading balance.")

    async def check_payout_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /checkpayout <payout_id>")
                return
            try:
                pid = int(context.args[0])
            except Exception:
                await self._reply(update, "❌ Invalid payout ID.")
                return
            result = await self.payment_service.check_payout_status(pid)
            if not result.get("success"):
                await self._reply(update, f"❌ Error: {result.get('error','unknown')}")
                return
            status = result.get("status", "unknown")
            await self._reply(update, f"📤 Payout {pid} status: {status}")
        except Exception as e:
            logger.error(f"Error in check_payout_cmd: {e}")
            await self._reply(update, "❌ Error checking payout.")

    async def request_payout_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only(update, context):
                return
            context.user_data["awaiting_payout_amount"] = True
            admin_id = update.effective_user.id
            try:
                bal = await self.db_manager.get_admin_balance(admin_id)
            except Exception:
                bal = 0.0
            await self._reply(
                update,
                f"💵 Enter payout amount in USD:\n\nBalance: ${bal:.2f}\nMinimum: $1.00\nExample: 10.00",
            )
        except Exception as e:
            logger.error(f"Error in request_payout_cmd: {e}")
            await self._reply(update, "❌ Error submitting payout request.")

    async def approve_payout_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            creator_id = getattr(config, "CREATOR_ID", 0)
            if update.effective_user.id != creator_id:
                await self._reply(update, "❌ Only the bot creator can approve payouts.")
                return
            context.user_data["awaiting_approve_payout_id"] = True
            await self._reply(update, "🪪 Enter payout ID to approve:")
        except Exception as e:
            logger.error(f"Error in approve_payout_cmd: {e}")
            await self._reply(update, "❌ Error starting approval.")

    async def set_finance_admin_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            uid = update.effective_user.id
            superadmins = getattr(config, "ADMIN_IDS", []) or []
            if uid not in superadmins:
                await self._reply(update, "❌ Only superadmin can set finance admin.")
                return
            args = context.args or []
            chat_id = None
            admin_id = None
            if len(args) >= 2:
                try:
                    chat_id = int(args[0])
                    admin_id = int(args[1])
                except Exception:
                    await self._reply(update, "Usage: /setfinanceadmin <chat_id> <admin_id>")
                    return
            elif len(args) == 1:
                try:
                    chat_id = int(args[0])
                except Exception:
                    await self._reply(update, "Usage: /setfinanceadmin <chat_id> <admin_id>")
                    return
            else:
                if update.effective_chat and update.effective_chat.type in {"group", "supergroup"}:
                    chat_id = update.effective_chat.id
                else:
                    await self._reply(update, "Usage: /setfinanceadmin <chat_id> <admin_id>")
                    return
            if admin_id is None:
                try:
                    admins = await context.bot.get_chat_administrators(chat_id)
                    owner = None
                    for a in admins:
                        if getattr(a, "status", "") == "creator":
                            owner = a.user.id
                            break
                    admin_id = owner or (admins[0].user.id if admins else None)
                except Exception:
                    admin_id = None
                if not admin_id:
                    await self._reply(update, "❌ Could not determine group owner/admin.")
                    return
            ok = await self.db_manager.set_group_finance_admin(int(chat_id), int(admin_id))
            if not ok:
                await self._reply(update, "❌ Failed to set finance admin.")
                return
            await self._reply(update, f"✅ Finance admin set for {chat_id}: {admin_id}")
        except Exception as e:
            logger.error(f"Error in set_finance_admin_cmd: {e}")
            await self._reply(update, "❌ Error setting finance admin.")

    async def handle_admin_text_input(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """DM-only admin text flows: ban days and autocheck defaulters paste."""
        try:
            if update.effective_chat.type != "private":
                return
            creator_id = getattr(config, "CREATOR_ID", 0)
            if update.effective_user.id != creator_id:
                if not await admin_only_dm(update, context):
                    return

            msg_obj = update.effective_message
            if not msg_obj:
                return
            text = (msg_obj.text or "").strip()
            chat_id = context.user_data.get("target_group")

            if context.user_data.get("awaiting_group_addfunds_amount"):
                context.user_data.pop("awaiting_group_addfunds_amount", None)
                try:
                    amount = float(text)
                    if amount <= 0:
                        raise ValueError()
                except Exception:
                    await self._reply(update, "❌ Invalid amount. Enter a positive number.")
                    return
                context.user_data["addfunds_amount"] = amount
                from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("⚡ From Personal Balance", callback_data="balance:groupfunds:usebalance")],
                        [InlineKeyboardButton("💳 Heleket", callback_data="pay:gateway:addgroupfunds:heleket")],
                        [InlineKeyboardButton("⬅️ Back", callback_data="balance:selectgroup")],
                    ]
                )
                await self._reply(update, f"Amount set: ${amount:.2f}. Choose funding method:", reply_markup=kb)
                return

            if context.user_data.get("awaiting_group_payout_amount"):
                context.user_data.pop("awaiting_group_payout_amount", None)
                gid = context.user_data.get("pay_group_id")
                try:
                    amount = float(text)
                    if amount <= 0:
                        raise ValueError()
                except Exception:
                    await self._reply(update, "❌ Invalid amount. Enter a positive number.")
                    return
                if not gid:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                bal = await self.db_manager.get_group_balance(int(gid))
                if amount > bal:
                    await self._reply(update, f"❌ Insufficient group balance. Available: ${bal:.2f}.")
                    return
                fa = await self.db_manager.get_group_finance_admin(int(gid))
                if fa != update.effective_user.id:
                    await self._reply(update, "❌ You are not authorized for payouts in this group.")
                    return
                context.user_data["payout_amount"] = amount
                context.user_data["awaiting_payout_network"] = True
                from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("Arbitrum One", callback_data="payout_network:arbitrum")],
                        [InlineKeyboardButton("BSC (BEP-20)", callback_data="payout_network:bsc")],
                        [InlineKeyboardButton("ETH (ERC-20)", callback_data="payout_network:eth")],
                        [InlineKeyboardButton("Polygon (ERC-20)", callback_data="payout_network:polygon")],
                        [InlineKeyboardButton("Solana", callback_data="payout_network:solana")],
                        [InlineKeyboardButton("TON", callback_data="payout_network:ton")],
                        [InlineKeyboardButton("Tron (TRC-20)", callback_data="payout_network:tron")],
                    ]
                )
                await self._reply(update, "🌐 Select USDT network for payout:", reply_markup=kb)
                return

            if context.user_data.get("awaiting_group_transfer_amount"):
                context.user_data.pop("awaiting_group_transfer_amount", None)
                gid = context.user_data.get("pay_group_id")
                try:
                    amount = float(text)
                    if amount <= 0:
                        raise ValueError()
                except Exception:
                    await self._reply(update, "❌ Invalid amount. Enter a positive number.")
                    return
                if not gid:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                bal = await self.db_manager.get_group_balance(int(gid))
                if amount > bal:
                    await self._reply(update, f"❌ Insufficient group balance. Available: ${bal:.2f}.")
                    return
                fa = await self.db_manager.get_group_finance_admin(int(gid))
                if fa != update.effective_user.id:
                    await self._reply(update, "❌ You are not authorized for this group.")
                    return
                ok = await self.db_manager.transfer_group_to_admin(int(gid), int(update.effective_user.id), amount)
                if not ok:
                    await self._reply(update, "❌ Transfer failed.")
                    return
                new_gb = await self.db_manager.get_group_balance(int(gid))
                await self._reply(update, f"✅ Transferred ${amount:.2f} to personal. Group balance: ${new_gb:.2f}")
                return

            # Ban days input
            if context.user_data.get("awaiting_ban_days"):
                context.user_data.pop("awaiting_ban_days", None)
                if not chat_id:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                try:
                    days = int(text)
                    if days < 1 or days > 365:
                        raise ValueError()
                except Exception:
                    await self._reply(update, "❌ Invalid days. Enter 1-365.")
                    return

                session, label = await self.session_service.get_relevant_session(chat_id)
                if not session:
                    await self._reply(update, "⚠️ No session context found.")
                    return
                sid = session.id if hasattr(session, "id") else session
                drops = await self.db_manager.get_drops_by_session(sid, chat_id)
                droppers_ids = {d.get("tg_id") for d in drops}
                signouts = await self.db_manager.get_session_signouts(sid, chat_id)
                signout_ids = {s.get("tg_id") for s in signouts}
                defaulters = droppers_ids - signout_ids

                from datetime import datetime, timedelta, timezone

                until_ts = int(
                    (datetime.now(timezone.utc) + timedelta(days=days)).timestamp()
                )
                from telegram import ChatPermissions

                restricted = 0
                for uid in defaulters:
                    try:
                        perms = ChatPermissions(can_send_messages=False)
                        await context.bot.restrict_chat_member(
                            chat_id, uid, perms, until_date=until_ts
                        )
                        restricted += 1
                    except Exception:
                        pass
                await self._reply(
                    update,
                    f"✅ Restricted {restricted} defaulter(s) for {days} day(s).",
                )
                return

            if context.user_data.get("awaiting_set_fine"):
                context.user_data.pop("awaiting_set_fine", None)
                if not chat_id:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                try:
                    amount = float(text)
                except Exception:
                    await self._reply(update, "❌ Invalid amount format.")
                    return
                await self.db_manager.update_group_settings(
                    chat_id, {"fine_amount": amount}
                )
                await self._reply(update, f"✅ Fine amount set to ${amount:.2f}")
                return

            if context.user_data.get("awaiting_set_drop"):
                context.user_data.pop("awaiting_set_drop", None)
                if not chat_id:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                try:
                    amount = float(text)
                except Exception:
                    await self._reply(update, "❌ Invalid amount format.")
                    return
                await self.db_manager.update_group_settings(
                    chat_id, {"drop_payment_amount": amount}
                )
                await self._reply(update, f"✅ Paid drop amount set to ${amount:.2f}")
                return

            if context.user_data.get("awaiting_set_mutefine"):
                context.user_data.pop("awaiting_set_mutefine", None)
                if not chat_id:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                try:
                    amount = float(text)
                except Exception:
                    await self._reply(update, "❌ Invalid amount format.")
                    return
                key = f"mute_fine_amount:{chat_id}"
                ok = await self.db_manager.set_config_value(key, f"{amount}")
                if not ok:
                    await self._reply(update, "❌ Failed to set mute fine amount.")
                    return
                await self._reply(update, f"✅ Mute fine amount set to ${amount:.2f}")
                return

            if context.user_data.get("awaiting_giveaway_winners"):
                context.user_data.pop("awaiting_giveaway_winners", None)
                try:
                    n = int(text)
                    if n < 1 or n > 1000:
                        raise ValueError()
                except Exception:
                    context.user_data["awaiting_giveaway_winners"] = True
                    await self._reply(update, "❌ Invalid number. Enter 1–1000 winners.")
                    return
                context.user_data["giveaway_winners"] = n
                context.user_data["awaiting_giveaway_amount"] = True
                await self._reply(update, "💵 Enter amount per user (USD):")
                return

            if context.user_data.get("awaiting_giveaway_amount"):
                context.user_data.pop("awaiting_giveaway_amount", None)
                try:
                    amt = float(text)
                    if amt <= 0 or amt > 10000:
                        raise ValueError()
                except Exception:
                    context.user_data["awaiting_giveaway_amount"] = True
                    await self._reply(update, "❌ Invalid amount. Enter 0.01–10000.00 USD.")
                    return
                context.user_data["giveaway_amount"] = amt
                context.user_data["awaiting_giveaway_duration"] = True
                await self._reply(update, "⏱ Enter duration in minutes:")
                return

            if context.user_data.get("awaiting_giveaway_duration"):
                context.user_data.pop("awaiting_giveaway_duration", None)
                try:
                    mins = int(text)
                    if mins < 1 or mins > 10080:
                        raise ValueError()
                except Exception:
                    context.user_data["awaiting_giveaway_duration"] = True
                    await self._reply(update, "❌ Invalid duration. Enter 1–10080 minutes.")
                    return
                context.user_data["giveaway_duration"] = mins
                groups = await self.db_manager.get_all_groups()
                if not groups:
                    await self._reply(update, "⚠️ No groups available.")
                    return
                from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                rows = []
                for g in groups[:10]:
                    gid = g.get("chat_id")
                    title = g.get("title") or str(gid)
                    rows.append([InlineKeyboardButton(title, callback_data=f"giveaway_group:{gid}")])
                rows.append([InlineKeyboardButton("❌ Cancel", callback_data="giveaway_cancel")])
                await self._reply(
                    update,
                    "🎯 Select the group for the giveaway:",
                    reply_markup=InlineKeyboardMarkup(rows),
                )
                return

            # Autocheck paste
            if context.user_data.get("awaiting_autocheck"):
                context.user_data.pop("awaiting_autocheck", None)
                if not chat_id:
                    await self._reply(update, "⚠️ No group selected.")
                    return
                import re

                pasted_usernames = set(
                    u.lower().lstrip("@")
                    for u in re.findall(r"\b@?([a-zA-Z0-9_]{1,15})\b", text or "")
                )
                if not pasted_usernames:
                    await self._reply(update, "⚠️ No usernames found in pasted text.")
                    return

                session = await self.db_manager.get_last_concluded_session_obj(chat_id)
                if not session:
                    await self._reply(update, "⚠️ No concluded session.")
                    return
                sid = session.id
                done = await self.db_manager.get_session_signouts(sid, chat_id)
                fake = []

                import aiosqlite

                async with aiosqlite.connect(self.db_manager.db_path) as db:
                    for s in done:
                        tg_id = s.get("tg_id")
                        tg_username = s.get("tg_username")
                        async with db.execute(
                            "SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,)
                        ) as cur:
                            row = await cur.fetchone()
                            if not row or not row[0]:
                                continue
                            x_user = row[0].lower().lstrip("@")
                            if x_user not in pasted_usernames:
                                fake.append((tg_id, tg_username, row[0]))
                    if not fake:
                        await self._reply(update, "✅ No fake done users found.")
                        return
                    # Penalize and remove
                    for tg_id, tg_username, x_user in fake:
                        try:
                            await db.execute(
                                "DELETE FROM done WHERE session_id=? AND chat_id=? AND tg_id=?",
                                (sid, chat_id, tg_id),
                            )
                            await db.commit()
                            # reputation -20
                            from ..services.reputation_service import ReputationService

                            rep = ReputationService(self.db_manager)
                            await rep.increment_reputation(
                                tg_id, -20, reason="fake_done"
                            )
                            # notify
                            from ..utils.messaging import safe_send_dm

                            await safe_send_dm(
                                context.bot,
                                tg_id,
                                "⚠️ You were flagged for Fake Done and penalized -20 points.",
                                group_id=chat_id,
                            )
                        except Exception:
                            pass
                # summary
                lines = ["❌ Fake Done Users Penalized (-20):"]
                lines += [f"- @{u} ({x})" for _, u, x in fake if u]
                await self._reply(update, "\n".join(lines))
                return

            # Payout request flow: amount -> network -> wallet -> confirm
            if context.user_data.get("awaiting_payout_amount"):
                context.user_data.pop("awaiting_payout_amount", None)
                try:
                    amount = float(text)
                    if amount <= 0:
                        raise ValueError()
                except Exception:
                    await self._reply(update, "❌ Invalid amount. Enter a positive number.")
                    return
                # Check admin balance
                admin_id = update.effective_user.id
                bal = await self.db_manager.get_admin_balance(admin_id)
                if amount > bal:
                    await self._reply(update, f"❌ Insufficient balance. Your balance is ${bal:.2f}.")
                    return
                context.user_data["payout_amount"] = amount
                context.user_data["awaiting_payout_network"] = True
                from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("Arbitrum One", callback_data="payout_network:arbitrum")],
                        [InlineKeyboardButton("BSC (BEP-20)", callback_data="payout_network:bsc")],
                        [InlineKeyboardButton("ETH (ERC-20)", callback_data="payout_network:eth")],
                        [InlineKeyboardButton("Polygon (ERC-20)", callback_data="payout_network:polygon")],
                        [InlineKeyboardButton("Solana", callback_data="payout_network:solana")],
                        [InlineKeyboardButton("TON", callback_data="payout_network:ton")],
                        [InlineKeyboardButton("Tron (TRC-20)", callback_data="payout_network:tron")],
                    ]
                )
                await self._reply(update, "🌐 Select USDT network for payout:", reply_markup=kb)
                return

            if context.user_data.get("awaiting_payout_wallet"):
                context.user_data.pop("awaiting_payout_wallet", None)
                wallet = text.strip()
                amount = context.user_data.pop("payout_amount", None)
                network = context.user_data.get("payout_network")
                if not amount:
                    await self._reply(update, "❌ Missing amount. Start again with /requestpayout.")
                    return
                if not network:
                    await self._reply(update, "❌ Missing network. Start again with /requestpayout.")
                    return
                try:
                    from ..utils.validators import validate_usdt_address
                    if not validate_usdt_address(network, wallet):
                        await self._reply(update, "❌ Address does not match selected network. Enter a valid address.")
                        # Re-request wallet
                        context.user_data["payout_amount"] = amount
                        context.user_data["awaiting_payout_wallet"] = True
                        return
                except Exception:
                    await self._reply(update, "❌ Error validating address. Try again.")
                    context.user_data["payout_amount"] = amount
                    context.user_data["awaiting_payout_wallet"] = True
                    return
                context.user_data["payout_wallet"] = wallet
                from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("✅ Confirm", callback_data="payout_confirm")],
                        [InlineKeyboardButton("❌ Cancel", callback_data="payout_cancel")],
                    ]
                )
                await self._reply(
                    update,
                    f"Please confirm payout request:\nAmount: ${amount:.2f} USDT\nNetwork: {network.upper()}\nAddress: {wallet}",
                    reply_markup=kb,
                )
                return

            # Payout approval flow: creator enters payout ID, bot initiates Heleket payout
            if context.user_data.get("awaiting_approve_payout_id") and update.effective_user.id == getattr(config, "CREATOR_ID", 0):
                context.user_data.pop("awaiting_approve_payout_id", None)
                try:
                    pid = int(text)
                except Exception:
                    await self._reply(update, "❌ Invalid payout ID. Enter a number.")
                    return

                # Load payout details, ensure pending
                try:
                    import aiosqlite
                    async with aiosqlite.connect(self.db_manager.db_path) as db:
                        db.row_factory = aiosqlite.Row
                        async with db.execute(
                            "SELECT admin_id, amount, currency, wallet_address, network, status FROM payouts WHERE id = ?",
                            (pid,),
                        ) as cur:
                            row = await cur.fetchone()
                        if not row:
                            await self._reply(update, "❌ Payout not found.")
                            return
                        admin_id = int(row["admin_id"]) if row["admin_id"] is not None else None
                        amount = float(row["amount"]) if row["amount"] is not None else 0.0
                        currency = str(row["currency"] or "USDT")
                        wallet = str(row["wallet_address"] or "")
                        network = str(row["network"] or "")
                        status = str(row["status"] or "pending")
                    if status != "pending":
                        await self._reply(update, f"⚠️ Payout {pid} is already {status}.")
                        return
                    if not wallet:
                        await self._reply(update, "❌ Missing wallet address for this payout.")
                        return
                except Exception:
                    await self._reply(update, "❌ Error loading payout details.")
                    return

                # Initiate Heleket payout
                result = await self.payment_service.create_payout(admin_id, amount, wallet, currency, network)
                if not result.get("success"):
                    await self._reply(update, f"❌ Payout initiation failed: {result.get('error') or 'unknown_error'}")
                    return

                payout_status = result.get("status") or "processing"
                tx_id = result.get("tx_id") or None
                ext_id = result.get("payout_id") or None

                # Record approval and external tx details
                approver = getattr(config, "CREATOR_USERNAME", "creator") or str(getattr(config, "CREATOR_ID", 0))
                await self.db_manager.update_payout_status(
                    pid,
                    payout_status,
                    approved_by=approver,
                    tx_id=tx_id,
                    external_id=ext_id,
                )

                try:
                    import aiosqlite
                    chat_id_for_payout = None
                    async with aiosqlite.connect(self.db_manager.db_path) as db:
                        db.row_factory = aiosqlite.Row
                        async with db.execute(
                            "SELECT chat_id FROM payouts WHERE id = ?",
                            (pid,),
                        ) as cur:
                            row2 = await cur.fetchone()
                            chat_id_for_payout = int(row2["chat_id"]) if row2 and row2["chat_id"] is not None else None
                    if chat_id_for_payout:
                        await self.db_manager.update_group_balance(
                            chat_id_for_payout,
                            -amount,
                            reason="payout_approved",
                            metadata=f"payout:{pid},tx:{tx_id or 'n/a'}",
                        )
                    else:
                        if admin_id and amount > 0:
                            await self.db_manager.update_admin_balance(
                                admin_id,
                                -amount,
                                reason="payout_approved",
                                metadata=f"payout:{pid},tx:{tx_id or 'n/a'}",
                            )
                except Exception:
                    pass

                # Notify creator and admin
                await self._reply(
                    update,
                    f"✅ Payout {pid} initiated via Heleket. Status: {payout_status}{(' | TX: ' + tx_id) if tx_id else ''}",
                )
                try:
                    if admin_id:
                        await safe_send_dm(
                            context.bot,
                            admin_id,
                            f"✅ Your payout (ID {pid}) has been initiated. Status: {payout_status}{(' | TX: ' + tx_id) if tx_id else ''}",
                        )
                except Exception:
                    pass
                return

            # Legacy tx-id step removed; payout is initiated automatically upon approval
        except Exception as e:
            logger.error(f"Error in handle_admin_text_input: {e}")
            try:
                await self._reply(update, "❌ Error processing input.")
            except Exception:
                pass

    async def handle_topics_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /topics command - show topic management interface."""
        try:
            if not await admin_only(update, context):
                return

            chat_id = update.effective_chat.id

            topics = await self.db_manager.get_group_topics(chat_id)
            group_info = await self.db_manager.get_group(chat_id)
            signout_topic_id = (group_info or {}).get("signout_topic_id")

            if not topics:
                await self._reply(
                    update,
                    "📋 **No Topics Found**\n\n"
                    "This group doesn't have any topics yet. Topics are created automatically "
                    "when users post in forum threads.\n\n"
                    "**Available Commands:**\n"
                    "• `/settopicmode <topic_id> <mode>` - Set topic mode\n"
                    "• `/setlinkscount <topic_id> <count>` - Set required reactions for links mode\n"
                    "• `/setsignout <topic_id>` - Set as signout topic",
                    parse_mode="Markdown",
                )
                return

            # Build topics list with current configuration
            topics_text = "📋 **Topics Configuration:**\n\n"

            for topic in topics:
                topic_id = topic.get("topic_id")
                topic_name = topic.get("topic_name", f"Topic {topic_id}")
                mode = topic.get("mode", "session")
                approved = topic.get("approved", False)

                # Parse links count from mode
                links_count = None
                if mode.startswith("links:"):
                    try:
                        links_count = int(mode.split(":")[1])
                    except Exception:
                        links_count = DEFAULT_LINKS_COUNT

                status_emoji = "✅" if approved else "⏳"
                mode_text = mode
                if signout_topic_id and topic_id == signout_topic_id:
                    mode_text = "Signout Topic"
                elif links_count:
                    mode_text = f"Links Mode ({links_count} reactions required)"
                elif mode == "session":
                    mode_text = "Session Mode"

                topics_text += f"{status_emoji} **{topic_name}** (ID: {topic_id})\n"
                topics_text += f"   Mode: {mode_text}\n"
                status_text = (
                    "Approved (auto)" if approved else "Pending (auto-approve when mode/signout set)"
                )
                topics_text += f"   Status: {status_text}\n\n"

            topics_text += "**Management Commands:**\n"
            topics_text += (
                "• `/settopicmode <topic_id> session` - Set to session mode\n"
            )
            topics_text += "• `/settopicmode <topic_id> links` - Set to links mode\n"
            topics_text += f"• `/setlinkscount <topic_id> <count>` - Set reaction count ({MIN_LINKS_COUNT}-{MAX_LINKS_COUNT})\n"
            topics_text += "• `/setsignout <topic_id>` - Set as signout topic\n\n"
            topics_text += "**Auto Approval:**\n"
            topics_text += (
                "Topics are automatically approved when you set their mode (session/links) or set them as signout.\n\n"
            )
            topics_text += "**Examples:**\n"
            topics_text += "• `/setlinkscount 123 25` - Require 25 reactions\n"
            topics_text += "• `/setlinkscount 456 50` - Require 50 reactions"

            await self._reply(update, topics_text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Error in handle_topics_command: {e}")
            await self._reply(update, "❌ Error loading topics list.")

    async def prunereactions_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            chat_id = update.effective_chat.id
            await self.db_manager.prune_reactions_history(chat_id)
            await self._reply(update, "✅ Pruned reactions history without affecting links counts.")
        except Exception as e:
            logger.error(f"Error in prunereactions_cmd: {e}")
            await self._reply(update, "❌ Error pruning reactions history.")

    async def set_topic_mode(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /settopicmode command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 2:
                await self._reply(
                    update,
                    "**Usage:** `/settopicmode <topic_id> <mode>`\n\n"
                    "**Available Modes:**\n"
                    "• `session` - Users can drop links during active sessions\n"
                    "• `links` - Users must get reactions before dropping links\n\n"
                    "**Examples:**\n"
                    "• `/settopicmode 123 session`\n"
                    "• `/settopicmode 123 links`\n\n"
                    "**Note:** After setting links mode, use `/setlinkscount` to specify reaction count.",
                    parse_mode="Markdown",
                )
                return

            try:
                topic_id = int(context.args[0])
                mode = context.args[1].lower()
            except ValueError:
                await self._reply(update, "❌ Invalid topic ID. Must be a number.")
                return

            if mode not in ["session", "links"]:
                await self._reply(
                    update,
                    "❌ Invalid mode. Use `session` or `links`.",
                    parse_mode="Markdown",
                )
                return

            chat_id = update.effective_chat.id

            # Check if topic exists
            topic = await self.topic_service.get_topic(topic_id, chat_id)
            if not topic:
                await self._reply(
                    update, f"❌ Topic {topic_id} not found in this group."
                )
                return

            # Set the mode
            if mode == "session":
                await self.topic_service.set_topic_mode(topic_id, chat_id, "session")
                try:
                    await self.topic_service.approve_topic(topic_id, True)
                except Exception:
                    pass
                await self._reply(
                    update,
                    f"✅ Topic **{topic_id}** set to **Session Mode**\n\n"
                    "Users can now drop links during active sessions.",
                    parse_mode="Markdown",
                )
            else:  # links mode
                # Get current links count or use default
                current_mode = topic.get("mode", "")
                links_count = DEFAULT_LINKS_COUNT
                if current_mode.startswith("links:"):
                    try:
                        links_count = int(current_mode.split(":")[1])
                    except Exception:
                        links_count = DEFAULT_LINKS_COUNT

                new_mode = f"links:{links_count}"
                await self.topic_service.set_topic_mode(topic_id, chat_id, new_mode)
                try:
                    await self.topic_service.approve_topic(topic_id, True)
                except Exception:
                    pass
                await self._reply(
                    update,
                    f"✅ Topic **{topic_id}** set to **Links Mode**\n\n"
                    f"Users need **{links_count} reactions** before they can drop links.\n\n"
                    f"Use `/setlinkscount {topic_id} <number>` to change the reaction count.",
                    parse_mode="Markdown",
                )

        except Exception as e:
            logger.error(f"Error in set_topic_mode: {e}")
            await self._reply(update, "❌ Error setting topic mode.")

    async def set_fine_amount(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setfine command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "Usage: `/setfine <amount_usd>`\n\nExample: `/setfine 5.00`",
                    parse_mode="Markdown",
                )
                return

            try:
                amount = float(context.args[0])
                if not validate_amount(amount):
                    raise ValueError("Invalid amount")
            except ValueError:
                await self._reply(update, "❌ Invalid amount format.")
                return

            chat_id = update.effective_chat.id

            # Update group fine amount
            await self.db_manager.update_group_settings(
                chat_id, {"fine_amount": amount}
            )

            await self._reply(
                update,
                f"✅ Fine amount set to **${amount:.2f}**",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in set_fine_amount: {e}")
            await self._reply(update, "❌ Error setting fine amount.")

    async def set_mute_fine_amount(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setmutefine command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "Usage: `/setmutefine <amount_usd>`\n\nExample: `/setmutefine 1.00`",
                    parse_mode="Markdown",
                )
                return

            try:
                amount = float(context.args[0])
            except Exception:
                await self._reply(update, "❌ Invalid amount format.")
                return

            chat_id = update.effective_chat.id
            key = f"mute_fine_amount:{chat_id}"
            ok = await self.db_manager.set_config_value(key, f"{amount}")
            if not ok:
                await self._reply(update, "❌ Failed to set mute fine amount.")
                return

            await self._reply(
                update,
                f"✅ Mute fine amount set to **${amount:.2f}**",
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Error in set_mute_fine_amount: {e}")
            await self._reply(update, "❌ Error setting mute fine amount.")

    async def handle_getid(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /getid <username> - admin only: lookup a user's TG id by username."""
        try:
            if not await admin_only(update, context):
                return

            if not context.args:
                await self._reply(update, "Usage: /getid <username or @username>")
                return

            query = context.args[0].lstrip("@")
            user_record = await self.db_manager.get_user_by_username(query)
            if user_record:
                tg_id = user_record.get("tg_id")
                tg_username = user_record.get("tg_username")
                await self._reply(
                    update,
                    f"👤 User: @{tg_username}\n🆔 TG ID: <code>{tg_id}</code>",
                    parse_mode="HTML",
                )
            else:
                await self._reply(update, "User not found in database.")

        except Exception as e:
            logger.error(f"Error in handle_getid: {e}")
            await self._reply(update, "❌ Error running /getid.")

    async def approve_topic_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /approve <topic_id> - approve a topic for drops (admin only)."""
        try:
            if not await admin_only(update, context):
                return

            if not context.args:
                await self._reply(update, "Usage: /approve <topic_id>")
                return

            try:
                topic_id = int(context.args[0])
            except ValueError:
                await self._reply(update, "❌ Invalid topic id. Must be a number.")
                return

            await self.topic_service.approve_topic(topic_id, True)
            await self._reply(update, f"✅ Topic {topic_id} approved.")
        except Exception as e:
            logger.error(f"Error in approve_topic_cmd: {e}")
            await self._reply(update, "❌ Error approving topic.")

    async def approve_group_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /approvegroup - approve/register the current group for bot usage (admin-only)."""
        try:
            chat = update.effective_chat
            user = update.effective_user
            creator_id = getattr(config, "CREATOR_ID", 0)

            # Allow creator to approve any group from DM via /approvegroup <group_id>
            if chat.type == "private" and user and int(user.id) == int(creator_id):
                if not context.args:
                    await self._reply(update, "Usage: /approvegroup <group_id>")
                    return
                try:
                    chat_id = int(context.args[0])
                except Exception:
                    await self._reply(update, "❌ Invalid group id.")
                    return
                title = None
                try:
                    grp = await context.bot.get_chat(chat_id)
                    title = getattr(grp, "title", None)
                except Exception:
                    title = None
                # Ensure group record exists
                await self.db_manager.add_group(chat_id, title or "Unknown")
                # Approve and set default mode to session, start trial
                await self.db_manager.set_group_approved(chat_id, True)
                try:
                    admins = await context.bot.get_chat_administrators(chat_id)
                    owner = None
                    for a in admins:
                        if getattr(a, "status", "") == "creator":
                            owner = a.user.id
                            break
                    finance_id = owner or (admins[0].user.id if admins else None)
                    if finance_id:
                        await self.db_manager.set_group_finance_admin(int(chat_id), int(finance_id))
                except Exception:
                    pass
                await self._reply(
                    update,
                    f"✅ Group approved: {title or chat_id}\nID: {chat_id}\nDefault mode set to Session.",
                )
                return

            # Normal path: run in the target group as an admin
            if not await admin_only(update, context):
                return
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ Use this command in the target group.")
                return
            chat_id = chat.id
            # Ensure group record exists
            await self.db_manager.add_group(chat_id, chat.title or "Unknown")
            # Approve and set default mode to session
            await self.db_manager.set_group_approved(chat_id, True)
            try:
                await self.db_manager.start_group_trial(chat_id)
            except Exception:
                pass
            try:
                admins = await context.bot.get_chat_administrators(chat_id)
                owner = None
                for a in admins:
                    if getattr(a, "status", "") == "creator":
                        owner = a.user.id
                        break
                finance_id = owner or (admins[0].user.id if admins else None)
                if finance_id:
                    await self.db_manager.set_group_finance_admin(int(chat_id), int(finance_id))
            except Exception:
                pass

            await self._reply(
                update,
                "✅ Group approved for bot usage. Default mode set to Session.\n"
                "Use /topics to manage topics, \n/setsignout <topic_id> to set signout topic, \n"
                "/setlinkscount <topic_id> <count> for Links Mode requirements.",
            )
        except Exception as e:
            logger.error(f"Error in approve_group_cmd: {e}")
            await self._reply(update, "❌ Error approving group.")

    async def giveaway_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            context.user_data.pop("giveaway_winners", None)
            context.user_data.pop("giveaway_amount", None)
            context.user_data.pop("giveaway_duration", None)
            context.user_data.pop("giveaway_chat_id", None)
            context.user_data["awaiting_giveaway_winners"] = True
            await self._reply(
                update,
                "🎁 <b>Giveaway Setup</b>\n\nEnter number of winners:",
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Error in giveaway_cmd: {e}")
            await self._reply(update, "❌ Error starting giveaway setup.")

    async def unapprove_topic_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /unapprove <topic_id> - revoke topic approval (admin only)."""
        try:
            if not await admin_only(update, context):
                return

            if not context.args:
                await self._reply(update, "Usage: /unapprove <topic_id>")
                return

            try:
                topic_id = int(context.args[0])
            except ValueError:
                await self._reply(update, "❌ Invalid topic id. Must be a number.")
                return

            await self.topic_service.approve_topic(topic_id, False)
            await self._reply(update, f"✅ Topic {topic_id} unapproved.")
        except Exception as e:
            logger.error(f"Error in unapprove_topic_cmd: {e}")
            await self._reply(update, "❌ Error unapproving topic.")

    async def audit_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /audit - show signed-out users and defaulters for relevant session."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            user = update.effective_user
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return

            chat_id = chat.id
            # Prefer active session, then last concluded
            session = await self.session_service.get_active_session(chat_id)
            if not session:
                if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                    session = await self.db_manager.get_last_concluded_session_obj(
                        chat_id
                    )
                else:
                    sid = await self.db_manager.get_last_concluded_session(chat_id)
                    session = None

            if not session and "sid" not in locals():
                await self._reply(
                    update, "⚠️ No active or concluded session found for this group."
                )
                return

            session_id = (
                session.id
                if session and hasattr(session, "id")
                else locals().get("sid")
            )

            # Get droppers and signouts
            drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
            droppers_ids = {d.get("tg_id") for d in drops}
            signouts = await self.db_manager.get_session_signouts(session_id, chat_id)
            signout_ids = {s.get("tg_id") for s in signouts}

            defaulters = droppers_ids - signout_ids

            lines = [f"🧾 Audit Report (session {session_id}):", "\nSigned-out users:"]
            if signouts:
                for s in signouts:
                    tg_id = s.get("tg_id")
                    tg_username = s.get("tg_username")
                    if tg_username:
                        lines.append(f"- @{tg_username} ({tg_id})")
                    else:
                        lines.append(f"- {tg_id}")
            else:
                lines.append("- None")

            lines.append("\nDefaulters (dropped but didn't sign out):")
            if defaulters:
                for d in drops:
                    tg_id = d.get("tg_id")
                    if tg_id in defaulters:
                        uname = d.get("tg_username") or str(tg_id)
                        lines.append(f"- @{uname} ({tg_id})")
            else:
                lines.append("- None")

            await self._reply(update, "\n".join(lines)[:4000])

        except Exception as e:
            logger.error(f"Error in audit_cmd: {e}")
            await self._reply(update, "❌ Error generating audit report.")

    async def session_history_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /sessionhistory [limit] - list recent concluded sessions with basic stats."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return

            chat_id = chat.id
            # parse optional limit
            limit = 10
            if context.args:
                try:
                    limit = int(context.args[0])
                except Exception:
                    limit = 10

            # Fetch recent concluded sessions (direct aiosqlite query)
            import aiosqlite

            rows = []
            try:
                async with aiosqlite.connect(self.db_manager.db_path) as conn:
                    conn.row_factory = aiosqlite.Row
                    async with conn.execute(
                        "SELECT id, chat_title, start_time, end_time FROM sessions WHERE chat_id = ? AND active = 0 ORDER BY end_time DESC LIMIT ?",
                        (chat_id, limit),
                    ) as cursor:
                        rows = await cursor.fetchall()
            except Exception as e:
                logger.error(f"Error fetching session history: {e}")
                await self._reply(update, "❌ Error fetching session history.")
                return

            if not rows:
                await self._reply(
                    update, "⚠️ No concluded sessions found for this group."
                )
                return

            lines = [f"📜 Last {len(rows)} concluded sessions:"]
            for r in rows:
                sid = r["id"]
                title = r.get("chat_title") or r.get("title") or "Group"
                started = r.get("start_time")
                ended = r.get("end_time")
                drops = await self.db_manager.get_drops_by_session(sid, chat_id)
                accepted = await self.db_manager.get_accepted_count_by_session(
                    sid, chat_id
                )
                lines.append(
                    f"- {sid} | {title} | {started or 'unknown'} → {ended or 'unknown'} | drops: {len(drops)} | accepted: {accepted}"
                )

            await self._reply(update, "\n".join(lines)[:4000])

        except Exception as e:
            logger.error(f"Error in session_history_cmd: {e}")
            await self._reply(update, "❌ Error generating session history.")

    async def set_drop_payment(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setdroppayment command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "Usage: `/setdroppayment <amount_usd>`\n\nExample: `/setdroppayment 6.00`",
                    parse_mode="Markdown",
                )
                return

            try:
                amount = float(context.args[0])
                if not validate_amount(amount):
                    raise ValueError("Invalid amount")
            except ValueError:
                await self._reply(update, "❌ Invalid amount format.")
                return

            chat_id = update.effective_chat.id

            # Update group drop payment amount
            await self.db_manager.update_group_settings(
                chat_id, {"drop_payment_amount": amount}
            )

            await self._reply(
                update,
                f"✅ Paid drop amount set to **${amount:.2f}**",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in set_drop_payment: {e}")
            await self._reply(update, "❌ Error setting drop payment amount.")

    async def set_fine(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            if len(context.args) < 1:
                await self._reply(update, "Usage: /setfine <amount>")
                return
            try:
                amount = float(context.args[0])
            except Exception:
                await self._reply(update, "❌ Invalid amount format.")
                return
            chat_id = update.effective_chat.id
            await self.db_manager.update_group_settings(
                chat_id, {"fine_amount": amount}
            )
            await self._reply(update, f"✅ Fine amount set to ${amount:.2f}")
        except Exception as e:
            logger.error(f"Error in set_fine: {e}")
            await self._reply(update, "❌ Error setting fine amount.")

    async def handle_summary(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /summary - show a summary of the relevant session (admin/group)."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            if chat.type not in ["group", "supergroup"]:
                await self._reply(
                    update,
                    "❌ This command must be used in a group to view that group's session summary.",
                )
                return

            chat_id = chat.id
            # Prefer active session object, else last concluded session object
            session = await self.session_service.get_active_session(chat_id)
            if not session:
                # fallback to DB helper that returns session object if available
                if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                    session = await self.db_manager.get_last_concluded_session_obj(
                        chat_id
                    )
                else:
                    sid = await self.db_manager.get_last_concluded_session(chat_id)
                    session = None

            if not session and "sid" not in locals():
                await self._reply(update, "⚠️ No session found for this group.")
                return

            session_id = (
                session.id
                if session and hasattr(session, "id")
                else locals().get("sid")
            )

            drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
            total = len(drops)
            accepted = await self.db_manager.get_accepted_count_by_session(
                session_id, chat_id
            )
            defaulters = max(0, total - accepted)

            message = (
                f"📊 Session Summary\n"
                f"Session ID: {session_id}\n"
                f"Total Drops: {total}\n"
                f"Accepted / Done: {accepted}\n"
                f"Defaulters: {defaulters}\n"
            )
            await self._reply(update, message)

        except Exception as e:
            logger.error(f"Error in handle_summary: {e}")
            await self._reply(update, "❌ Error generating session summary.")

    async def handle_getdroplist(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /getdroplist - list droppers for the last or active session."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            chat_id = chat.id
            session = await self.session_service.get_active_session(chat_id)
            if not session:
                if hasattr(self.db_manager, "get_signout_active_session_obj"):
                    session = await self.db_manager.get_signout_active_session_obj(
                        chat_id
                    )
                if not session:
                    if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                        session = await self.db_manager.get_last_concluded_session_obj(
                            chat_id
                        )
                    else:
                        sid = await self.db_manager.get_last_concluded_session(chat_id)
                        session = None

            if not session and "sid" not in locals():
                await self._reply(update, "⚠️ No session found to list droppers.")
                return

            session_id = (
                session.id
                if session and hasattr(session, "id")
                else locals().get("sid")
            )

            drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
            if not drops:
                await self._reply(update, "No drops found for this session.")
                return

            text = "📋 Droppers list:\n\n"
            for i, d in enumerate(drops, 1):
                uname = d.get("tg_username") or str(d.get("tg_id"))
                link = d.get("link")
                text += f"{i}. {uname} — {link}\n"

            # If too long, send as file
            if len(text) > 3500:
                from io import StringIO

                bio = StringIO(text)
                bio.seek(0)
                await update.effective_user.send_document(
                    document=bio, filename=f"droplist_{session_id}.txt"
                )
                await self._reply(update, "✅ Droplist sent to your DM.")
            else:
                await self._reply(update, text)

        except Exception as e:
            logger.error(f"Error in handle_getdroplist: {e}")
            await self._reply(update, "❌ Error fetching droplist.")

    async def handle_export(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /export - export concluded session drops as CSV to admin DM."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            chat_id = chat.id
            session = (
                await self.db_manager.get_last_concluded_session_obj(chat_id)
                if hasattr(self.db_manager, "get_last_concluded_session_obj")
                else None
            )
            if not session:
                session_id = await self.db_manager.get_last_concluded_session(chat_id)
            else:
                session_id = session.id

            if not session_id:
                await self._reply(
                    update, "⚠️ No concluded session to export in this group."
                )
                return

            drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
            if not drops:
                await self._reply(update, "No drops to export for this session.")
                return

            import csv
            from io import StringIO

            output = StringIO()
            writer = csv.writer(output)
            writer.writerow(
                ["tg_id", "tg_username", "x_username", "link", "timestamp", "accepted"]
            )
            for d in drops:
                writer.writerow(
                    [
                        d.get("tg_id"),
                        d.get("tg_username"),
                        d.get("x_username"),
                        d.get("link"),
                        d.get("timestamp"),
                        int(d.get("accepted") or 0),
                    ]
                )

            output.seek(0)
            await update.effective_user.send_document(
                document=output, filename=f"export_session_{session_id}.csv"
            )
            await self._reply(update, "✅ Export sent to your DM.")

        except Exception as e:
            logger.error(f"Failed to export/send CSV: {e}")
            await self._reply(update, f"❌ Failed to send export: {e}")

    async def handle_clearsession(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Admin command /clearsession - delete drops and signouts for the active or last session."""
        try:
            if not await admin_only(update, context):
                return

            chat = update.effective_chat
            chat_id = chat.id
            # Prefer active session object then last concluded
            session = await self.session_service.get_active_session(chat_id)
            if session:
                session_id = (
                    session.id
                    if hasattr(session, "id")
                    else (
                        session.get("id") if isinstance(session, dict) else int(session)
                    )
                )
            else:
                if hasattr(self.db_manager, "get_last_concluded_session_obj"):
                    last = await self.db_manager.get_last_concluded_session_obj(chat_id)
                    session_id = last.id if last else None
                else:
                    session_id = await self.db_manager.get_last_concluded_session(
                        chat_id
                    )

            if not session_id:
                await self._reply(update, "⚠️ No session found to clear.")
                return

            # Delete messages in chat for this session
            try:
                drops = await self.db_manager.get_drops_by_session(session_id, chat_id)
                for d in drops:
                    mid = d.get("message_id")
                    bmid = d.get("bot_message_id")
                    if mid:
                        try:
                            await context.bot.delete_message(chat_id=chat_id, message_id=int(mid))
                        except Exception as e:
                            logger.error(f"Failed to delete original message {mid} in chat {chat_id}: {e}")
                    if bmid:
                        try:
                            await context.bot.delete_message(chat_id=chat_id, message_id=int(bmid))
                        except Exception as e:
                            logger.error(f"Failed to delete bot message {bmid} in chat {chat_id}: {e}")
            except Exception as e:
                logger.error(f"Error while deleting session messages: {e}")

            # Delete drops and signouts for the session in database
            await self.db_manager.delete_drops_by_session(session_id, chat_id)
            await self.db_manager.delete_signouts_by_session(session_id, chat_id)

            await self._reply(
                update, f"✅ Cleared session data for session {session_id}."
            )

        except Exception as e:
            logger.error(f"Error in handle_clearsession: {e}")
            await self._reply(update, "❌ Error clearing session data.")

    async def set_max_drops(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setmaxdrops command."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(
                    update,
                    "Usage: `/setmaxdrops <number>`\n\nExample: `/setmaxdrops 2`",
                    parse_mode="Markdown",
                )
                return

            try:
                max_drops = int(context.args[0])
                if max_drops < 1 or max_drops > 10:
                    raise ValueError("Invalid number")
            except ValueError:
                await self._reply(update, "❌ Invalid number. Use 1-10.")
                return

            chat_id = update.effective_chat.id

            # Update group max drops per session
            await self.db_manager.update_group_settings(
                chat_id, {"max_drops_per_session": max_drops}
            )

            await self._reply(
                update,
                f"✅ Max drops per session set to **{max_drops}**",
                parse_mode="Markdown",
            )

        except Exception as e:
            logger.error(f"Error in set_max_drops: {e}")
            await self._reply(update, "❌ Error setting max drops.")

    async def pending_payments(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /pendingpayments command scoped to selected group."""
        try:
            if not await admin_only_dm(update, context):
                return
            gid = context.user_data.get("target_group")
            if not gid:
                await self._reply(update, "Select a group in /admin first.")
                return
            async with __import__('aiosqlite').connect(self.db_manager.db_path) as db:
                db.row_factory = __import__('aiosqlite').Row
                async with db.execute(
                    "SELECT user_id, amount, currency, purpose, created_at FROM payments WHERE status='pending' AND chat_id = ? ORDER BY created_at DESC",
                    (gid,),
                ) as cursor:
                    payments = [dict(row) for row in await cursor.fetchall()]

            if not payments:
                await self._reply(
                    update,
                    "💰 **No Pending Payments**\n\n"
                    "All payments have been processed or there are no payments yet.",
                    parse_mode="Markdown",
                )
                return

            payments_text = "💰 **Pending Payments:**\n\n"

            for payment in payments:
                user_id = payment.get("user_id")
                amount = payment.get("amount", 0)
                currency = payment.get("currency", "USD")
                purpose = payment.get("purpose", "Unknown")
                created_at = payment.get("created_at", "Unknown")

                payments_text += f"**User:** {user_id}\n"
                payments_text += f"**Amount:** {amount:.2f} {currency}\n"
                payments_text += f"**Purpose:** {purpose}\n"
                payments_text += f"**Created:** {created_at}\n\n"

            await self._reply(update, payments_text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Error in pending_payments: {e}")
            await self._reply(update, "❌ Error loading pending payments.")

    async def set_reminder(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /setreminder <seconds> - set reminder interval for signout reminders."""
        try:
            if not await admin_only(update, context):
                return

            if len(context.args) < 1:
                await self._reply(update, "Usage: /setreminder <seconds>")
                return

            try:
                secs = int(context.args[0])
                if secs < 5 or secs > 86400:
                    raise ValueError()
            except Exception:
                await self._reply(
                    update, "❌ Invalid value. Provide seconds (5-86400)."
                )
                return

            chat_id = update.effective_chat.id
            await self.db_manager.update_group_settings(
                chat_id, {"reminder_interval": secs}
            )
            await self._reply(update, f"✅ Reminder interval set to {secs} seconds.")

        except Exception as e:
            logger.error(f"Error in set_reminder: {e}")
            await self._reply(update, "❌ Error setting reminder interval.")

    async def payment_settings(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /paymentsettings command."""
        try:
            if not await admin_only(update, context):
                return

            chat_id = update.effective_chat.id
            group_info = await self.db_manager.get_group(chat_id)

            fine_amount = group_info.get("fine_amount", config.DEFAULT_FINE_AMOUNT)
            drop_amount = group_info.get(
                "drop_payment_amount", config.DEFAULT_DROP_PAYMENT
            )

            settings_text = f"""
💰 **Payment Settings**

**Current Configuration:**
• Fine Amount: ${fine_amount:.2f}
• Paid Drop: ${drop_amount:.2f}

**Available Commands:**
• `/setfine <amount>` - Set ban fine amount
• `/setdroppayment <amount>` - Set paid drop amount
• `/setupgateway` - Configure payment gateway
• `/viewgateways` - View configured gateways
• `/togglegateway <name>` - Enable/disable gateway
• `/deletegateway <name>` - Remove gateway

**Gateway Management:**
Use `/setupgateway` to configure the Heleket payment gateway.
            """

            await self._reply(update, settings_text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Error in payment_settings: {e}")
            await self._reply(update, "❌ Error loading payment settings.")

    async def handle_admin_commands(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /admincommands - list admin-only commands and guidance."""
        try:
            if not await admin_only(update, context):
                return
                text = (
                    "🛠️ **Admin Commands**\n\n"
                    "• /admin — DM admin panel (select group, manage sessions/topics/payments/bans)\n"
                    "• /approvegroup — Approve/register a group\n"
                    "   - Run in group (admin only), or\n"
                    "   - In DM as creator: /approvegroup <group_id>\n"
                    "• /topics — Manage topics and modes\n"
                    "• /settopicmode — Set topic mode (session or links:N)\n"
                    "• /setsignout — Set signout topic\n"
                    "• /setlinkscount — Set reaction requirement for Links Mode\n"
                    "• /setmaxdrops — Set maximum drops per session (session mode)\n"
                "• /startsession — Start session (group or topic)\n"
                "• /endsession — End session and start signout\n"
                "• /signout — Start signout period manually\n"
                "• /stopsignout — Stop signout period\n"
                "• /summary /audit /getdroplist /sessionhistory — Session tools\n"
                "• /export /clearsession — Export or clear session data\n"
                "• /warn /removewarn — Warning system\n"
                "• /warndefaulters /bandefaulters /mutedefaulters — Defaulter management\n"
                "• /ban /unban /mute /unmute /appeal — Ban/mute workflows\n"
                "• /balance /requestpayout /checkpayout /approvepayout — Admin payments\n"
                "• /payfine /payunmute /buydrop /checkpayment /pendingpayments — User payments\n"
                "• /scam — Review last session scam attempts\n"
                "\n"
                "**Permissions Controls**\n"
                "• /sr — Enable media-only mode\n"
                "• /er — Restore normal permissions\n"
                "\n"
                "**XID Change Management**\n"
                "• /viewpending — List pending XID change requests\n"
                "• /approve <tg_id> — Approve a pending XID change\n"
                "• /unapprove <tg_id> — Deny a pending XID change\n"
                "\n"
                "**Reputation Tools**\n"
                "• /userpoint <tg_id> — View a user’s points\n"
                "• /addpoints <tg_id> <delta> — Add points to a user\n"
            )
            await self._reply(update, text, parse_mode="Markdown")
        except Exception as e:
            logger.error(f"Error in handle_admin_commands: {e}")
            await self._reply(update, "❌ Error loading admin commands.")

    async def adminmanual_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if getattr(update.effective_chat, "type", None) != "private":
                await self._reply(update, "This manual is available in bot DM.")
                return
            uid = update.effective_user.id if update.effective_user else 0
            allow = False
            try:
                allow = uid in getattr(__import__('config'), 'ADMIN_IDS', [])
            except Exception:
                allow = False
            if not allow:
                groups = await self.db_manager.get_all_groups()
                for g in groups:
                    reg = await self.db_manager.get_group_registrar(int(g.get('chat_id')))
                    if reg and int(reg) == int(uid):
                        allow = True
                        break
            if not allow:
                await self._reply(update, "🚫 Access Denied\n\nThis manual is available to admins and users who registered a group with this bot.")
                return
            text = (
                "📖 Admin Manual\n\n"
                "Sessions:\n"
                "/startsession, /endsession, /signout, /stopsignout\n"
                "/summary, /audit, /getdroplist, /sessionhistory\n\n"
                "Topics:\n"
                "/topics, /settopicmode <topic_id> <session|links:N>, /setsignout, /setlinkscount\n\n"
                "Payments:\n"
                "Admin: /balance, /requestpayout, /checkpayout, /approvepayout\n"
                "Users: /payfine, /payunmute, /buydrop, /checkpayment, /pendingpayments, /pay\n\n"
                "Subscriptions:\n"
                "Per-group subscriptions via /pay → Subscribe Group. New approvals start a 7-day trial. Unpaid groups remain inactive for non-admins.\n\n"
                "Custom Bot:\n"
                "/custombot (DM) intake: bot name, superadmin usernames → Heleket fee → creator receives bot name, usernames, and resolved admin IDs. One group per custom bot; per-group subscription applies (with 7-day trial).\n\n"
                "Moderation:\n"
                "/warn, /removewarn, /warndefaulters, /mutedefaulters, /bandefaulters\n"
                "/ban, /unban, /mute, /unmute, /appeal\n\n"
                "Permissions:\n"
                "/sr (media-only), /er (restore)\n\n"
                "XID & Anti-Scam:\n"
                "/viewpending, /approve <tg_id>, /unapprove <tg_id>\n"
                "/scam — show last session scam attempts (restricted owner/duplicate/etc.)\n\n"
                "Reputation:\n"
                "/userpoint <tg_id>, /addpoints <tg_id> <delta>\n"
            )
            try:
                await self._reply(update, text)
            except Exception:
                await self._reply(update, text)
        except Exception as e:
            logger.error(f"Error in adminmanual_cmd: {e}")
            try:
                await self._reply(update, "📖 Admin Manual\n\nUse /admincommands for a concise list.")
            except Exception:
                pass

    async def superadminmanual_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            # Only platform owner/superadmins in DM
            if not await admin_only_dm(update, context):
                return
            uid = update.effective_user.id if update.effective_user else 0
            superadmins = getattr(config, "ADMIN_IDS", []) or []
            if int(uid) not in [int(x) for x in superadmins]:
                await self._reply(update, "❌ Superadmin access required.")
                return
            text = (
                "📖 Superadmin Manual\n\n"
                "Finance:\n"
                "/approvepayout <id> — Approve payout requests\n"
                "/checkpayout <id> — Check payout status\n"
                "/setfinanceadmin <chat_id> <admin_id> — Assign finance admin for group\n\n"
                "Payments:\n"
                "Gateways are centrally configured; you can manage Heleket via DM.\n"
                "/setupgateway — Configure Heleket gateway (DM)\n"
                "/viewgateways — View configured gateways (DM)\n"
                "/togglegateway <name> — Enable/disable a gateway (DM)\n"
                "/deletegateway <name> — Remove gateway configuration (DM)\n\n"
                "Groups:\n"
                "/approvegroup — Approve/register group (DM: /approvegroup <group_id>)\n\n"
                "Security & Ops:\n"
                "Monitor admin balances (/balance), payouts, and pending payments.\n"
                "Review defaulters and bans using admin tools.\n"
                "Creator Options:\n"
                "/set_support_username <username> — Set support contact username (DM)\n"
            )
            await self._reply(update, text)
        except Exception as e:
            logger.error(f"Error in superadminmanual_cmd: {e}")
            await self._reply(update, "❌ Error loading superadmin manual.")

    async def set_free_group_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only_dm(update, context):
                return
            uid = update.effective_user.id if update.effective_user else 0
            superadmins = getattr(config, "ADMIN_IDS", []) or []
            if int(uid) not in [int(x) for x in superadmins]:
                await self._reply(update, "❌ Superadmin access required.")
                return
            if len(context.args) < 2:
                await self._reply(update, "Usage: /setfreegroup <chat_id> <on|off>")
                return
            try:
                chat_id = int(context.args[0])
            except Exception:
                await self._reply(update, "❌ Invalid group id.")
                return
            mode = (context.args[1] or "").strip().lower()
            enabled = mode in {"on", "true", "1", "enable", "enabled"}
            ok = await self.db_manager.set_group_free_mode(chat_id, enabled)
            if ok:
                await self._reply(update, f"✅ Free mode {'enabled' if enabled else 'disabled'} for group {chat_id}.")
            else:
                await self._reply(update, "❌ Failed to update free mode.")
        except Exception as e:
            logger.error(f"Error in set_free_group_cmd: {e}")
            await self._reply(update, "❌ Error setting free mode.")

    async def add_user_balance_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only_dm(update, context):
                return
            uid = update.effective_user.id if update.effective_user else 0
            superadmins = getattr(config, "ADMIN_IDS", []) or []
            if int(uid) not in [int(x) for x in superadmins]:
                await self._reply(update, "❌ Superadmin access required.")
                return
            if len(context.args) < 2:
                await self._reply(update, "Usage: /adduserbalance <user_id> <amount>")
                return
            try:
                target = int(context.args[0])
                amount = float(context.args[1])
            except Exception:
                await self._reply(update, "❌ Provide numeric user ID and amount.")
                return
            ok = await self.db_manager.update_user_balance(target, amount, reason="superadmin_credit", metadata="manual")
            if ok:
                await self._reply(update, f"✅ Credited ${amount:.2f} to user {target}.")
            else:
                await self._reply(update, "❌ Failed to credit user balance.")
        except Exception as e:
            logger.error(f"Error in add_user_balance_cmd: {e}")
            await self._reply(update, "❌ Error crediting user balance.")

    async def add_group_balance_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only_dm(update, context):
                return
            uid = update.effective_user.id if update.effective_user else 0
            superadmins = getattr(config, "ADMIN_IDS", []) or []
            if int(uid) not in [int(x) for x in superadmins]:
                await self._reply(update, "❌ Superadmin access required.")
                return
            if len(context.args) < 2:
                await self._reply(update, "Usage: /addgroupbalance <chat_id> <amount>")
                return
            try:
                chat_id = int(context.args[0])
                amount = float(context.args[1])
            except Exception:
                await self._reply(update, "❌ Provide numeric group ID and amount.")
                return
            ok = await self.db_manager.update_group_balance(chat_id, amount, reason="superadmin_credit", metadata="manual")
            if ok:
                await self._reply(update, f"✅ Credited ${amount:.2f} to group {chat_id}.")
            else:
                await self._reply(update, "❌ Failed to credit group balance.")
        except Exception as e:
            logger.error(f"Error in add_group_balance_cmd: {e}")
            await self._reply(update, "❌ Error crediting group balance.")

    async def stats_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /stats - show bot statistics (admin only)."""
        try:
            if not await admin_only(update, context):
                return

            chat_id = update.effective_chat.id
            total_sessions = await self.db_manager.get_active_sessions_count(chat_id)
            total_drops = await self.db_manager.get_total_drops_count(chat_id)
            total_users = await self.db_manager.get_user_count(chat_id)
            pending_payments = await self.db_manager.get_pending_payments_count()

            msg = (
                "📊 **Bot Stats**\n\n"
                f"Active Sessions: {total_sessions}\n"
                f"Total Drops: {total_drops}\n"
                f"Registered Users: {total_users}\n"
                f"Pending Payments: {pending_payments}"
            )
            await self._reply(update, msg, parse_mode="Markdown")
        except Exception as e:
            logger.error(f"Error in stats_cmd: {e}")
            await self._reply(update, "❌ Error loading stats.")

    async def set_support_username_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only_dm(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /set_support_username <username>")
                return
            username = context.args[0].strip()
            ok = await self.db_manager.set_support_username(username)
            if ok:
                await self._reply(update, f"✅ Support username set to {username}")
            else:
                await self._reply(update, "❌ Failed to save support username.")
        except Exception as e:
            logger.error(f"Error in set_support_username_cmd: {e}")
            await self._reply(update, "❌ Error setting support username.")

    async def scam_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only(update, context):
                return
            chat = update.effective_chat
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return
            chat_id = chat.id
            rows = await self.db_manager.get_scam_last(chat_id)
            if not rows:
                await self._reply(update, "No scam records for the last session.")
                return
            title = chat.title or str(chat_id)
            lines = [f"🚨 Scam Attempts — Last Session ({title})"]
            for r in rows[:200]:
                d_un = r.get("dropper_username") or str(r.get("dropper_tg_id"))
                o_un = r.get("owner_username") or str(r.get("owner_tg_id"))
                xid = r.get("x_username") or "unknown"
                reason = r.get("reason") or ""
                lines.append(f"• @{d_un} used @{xid} linked to @{o_un} — {reason}")
            text = "\n".join(lines)
            await self._reply(update, text[:4000])
        except Exception as e:
            logger.error(f"Error in scam_cmd: {e}")
            await self._reply(update, "❌ Error loading scam records.")

    async def userpoint_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /userpoint <tg_id>")
                return
            try:
                tg_target = int(context.args[0])
            except Exception:
                await self._reply(update, "❌ Provide a valid numeric Telegram ID.")
                return
            score = await self.db_manager.get_reputation_score(tg_target)
            await self._reply(update, f"User {tg_target} reputation: {score} pts")
        except Exception as e:
            logger.error(f"Error in userpoint_cmd: {e}")
            await self._reply(update, "❌ Error fetching user points.")

    async def addpoints_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            if len(context.args) < 2:
                await self._reply(update, "Usage: /addpoints <tg_id> <points>")
                return
            try:
                tg_target = int(context.args[0])
                points = int(context.args[1])
            except Exception:
                await self._reply(update, "❌ Provide numeric Telegram ID and points.")
                return
            new_score = await self.db_manager.add_reputation_points(tg_target, points)
            await self._reply(
                update, f"✅ Updated reputation for {tg_target}: {new_score} pts"
            )
            try:
                await safe_send_dm(
                    context.bot,
                    tg_target,
                    f"✅ An admin adjusted your reputation by {points:+d}. New score: {new_score}",
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error in addpoints_cmd: {e}")
            await self._reply(update, "❌ Error updating points.")

    async def sr_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only(update, context):
                return
            chat = update.effective_chat
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return
            try:
                bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
                if bot_member.status not in ["administrator", "creator"]:
                    await self._reply(update, "❌ Bot must be an admin.")
                    return
            except Exception:
                await self._reply(update, "❌ Unable to verify bot permissions.")
                return
            perms = ChatPermissions(
                can_send_messages=False,
                can_send_audios=False,
                can_send_documents=False,
                can_send_photos=True,
                can_send_videos=True,
                can_send_video_notes=False,
                can_send_voice_notes=False,
                can_send_polls=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_change_info=False,
                can_add_web_page_previews=False,
            )
            await context.bot.set_chat_permissions(chat.id, perms)
            await self._reply(update, "✅ Media-only mode enabled.")
        except Exception as e:
            logger.error(f"Error in sr_cmd: {e}")
            await self._reply(update, "❌ Failed to enable media-only mode.")

    async def er_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            if not await admin_only(update, context):
                return
            chat = update.effective_chat
            if chat.type not in ["group", "supergroup"]:
                await self._reply(update, "❌ This command must be used in a group.")
                return
            try:
                bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
                if bot_member.status not in ["administrator", "creator"]:
                    await self._reply(update, "❌ Bot must be an admin.")
                    return
            except Exception:
                await self._reply(update, "❌ Unable to verify bot permissions.")
                return
            perms = ChatPermissions(
                can_send_messages=True,
                can_send_audios=False,
                can_send_documents=True,
                can_send_photos=True,
                can_send_videos=True,
                can_send_video_notes=False,
                can_send_voice_notes=False,
                can_send_polls=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_change_info=False,
                can_add_web_page_previews=True,
            )
            await context.bot.set_chat_permissions(chat.id, perms)
            await self._reply(update, "✅ Permissions restored.")
        except Exception as e:
            logger.error(f"Error in er_cmd: {e}")
            await self._reply(update, "❌ Failed to restore permissions.")

    async def viewpending_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            pending = await self.db_manager.get_pending_xid_changes()
            if not pending:
                await self._reply(update, "No pending XID changes.")
                return
            lines = []
            for r in pending:
                tg_id = r.get("tg_id")
                tg_username = r.get("tg_username") or str(tg_id)
                cur_x = r.get("x_username") or ""
                pen = r.get("pending_x") or ""
                lines.append(
                    f"@{tg_username} ({tg_id}) — current: {cur_x or '-'} → pending: {pen}"
                )
            await self._reply(update, "\n".join(lines)[:4000])
        except Exception as e:
            logger.error(f"Error in viewpending_cmd: {e}")
            await self._reply(update, "❌ Error loading pending changes.")

    async def approve_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /approve <tg_id>")
                return
            try:
                tg_target = int(context.args[0])
            except Exception:
                await self._reply(update, "❌ Provide a valid numeric Telegram ID.")
                return
            # Check for pending value and conflict before approval
            pend_list = await self.db_manager.get_pending_xid_changes()
            pending_rec = None
            for r in (pend_list or []):
                try:
                    if int(r.get("tg_id")) == int(tg_target):
                        pending_rec = r
                        break
                except Exception:
                    continue
            if not pending_rec or not pending_rec.get("pending_x"):
                await self._reply(update, "No pending XID change for that user.")
                return
            desired = str(pending_rec.get("pending_x")).lstrip("@")
            mapped = await self.db_manager.get_tg_by_xid(desired)
            if mapped is not None and int(mapped) != int(tg_target):
                await self._reply(update, f"❌ Cannot approve: '@{desired}' is already assigned to another account ({mapped}).")
                return
            new_x = await self.db_manager.approve_xid_change(tg_target)
            if not new_x:
                await self._reply(update, "❌ Approval failed (possibly conflicting handle).")
                return
            await self._reply(
                update, f"✅ Approved XID change for {tg_target} → {new_x}"
            )
            try:
                await safe_send_dm(
                    context.bot,
                    tg_target,
                    f"✅ Your XID change has been approved. New XID: {new_x}",
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error in approve_cmd: {e}")
            await self._reply(update, "❌ Error approving XID change.")

    async def unapprove_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            if not await admin_only(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /unapprove <tg_id>")
                return
            try:
                tg_target = int(context.args[0])
            except Exception:
                await self._reply(update, "❌ Provide a valid numeric Telegram ID.")
                return
            denied = await self.db_manager.deny_xid_change(tg_target)
            if not denied:
                await self._reply(update, "No pending XID change for that user.")
                return
            await self._reply(
                update, f"✅ Denied XID change for {tg_target} (was: {denied})"
            )
            try:
                await safe_send_dm(
                    context.bot,
                    tg_target,
                    f"❌ Your XID change request ({denied}) was denied.",
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error in unapprove_cmd: {e}")
            await self._reply(update, "❌ Error denying XID change.")

    async def warn_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /warn <@username> [reason] - add a warning, auto-ban at 3."""
        try:
            if not await admin_only(update, context):
                return

            if not context.args:
                await self._reply(update, "Usage: /warn <@username> [reason]")
                return

            username = context.args[0].lstrip("@")
            reason = " ".join(context.args[1:]) if len(context.args) > 1 else ""
            chat_id = update.effective_chat.id

            user_record = await self.db_manager.get_user_by_username(username)
            if not user_record:
                await self._reply(update, f"User @{username} not found.")
                return

            tg_id = user_record.get("tg_id")
            count = await self.db_manager.add_warning(chat_id, tg_id, reason)

            if count >= 3:
                await self._reply(
                    update,
                    f"🚫 User @{username} has reached 3 warnings and will be banned.",
                )
                try:
                    from ..handlers.ban_handlers import BanHandlers

                    ban_handler = BanHandlers(self.db_manager, self.db_manager.db_path)
                    await ban_handler._execute_ban(
                        chat_id,
                        tg_id,
                        update.effective_user.id,
                        "warnings",
                        None,
                        context,
                    )
                except Exception as e:
                    logger.error(f"Error auto-banning: {e}")

            keyboard = [
                [
                    InlineKeyboardButton(
                        "Remove Warning", callback_data=f"removewarn:{tg_id}"
                    )
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await self._reply(
                update,
                f"⚠️ Warning added for @{username} (now {count}).\nReason: {reason if reason else 'No reason provided.'}",
                reply_markup=reply_markup,
            )
        except Exception as e:
            logger.error(f"Error in warn_cmd: {e}")
            await self._reply(update, "❌ Error adding warning.")

    async def removewarn_cmd(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /removewarn <@username> - remove one warning (admin-only)."""
        try:
            if not await admin_only(update, context):
                return
            if not context.args:
                await self._reply(update, "Usage: /removewarn <@username>")
                return
            username = context.args[0].lstrip("@")
            chat_id = update.effective_chat.id
            user_record = await self.db_manager.get_user_by_username(username)
            if not user_record:
                await self._reply(update, f"User @{username} not found.")
                return
            tg_id = user_record.get("tg_id")
            count = await self.db_manager.remove_warning(chat_id, tg_id)
            await self._reply(
                update, f"✅ Removed one warning for @{username}. Now at {count}."
            )
        except Exception as e:
            logger.error(f"Error in removewarn_cmd: {e}")
            await self._reply(update, "❌ Error removing warning.")

    async def removewarn_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Callback handler for inline 'Remove Warning' button (admin-only)."""
        try:
            query = update.callback_query
            chat_id = update.effective_chat.id
            user_id = update.effective_user.id
            from ..utils.admin_check import is_admin

            if not await is_admin(user_id, chat_id, context):
                await query.answer("Only admins can remove warnings.", show_alert=True)
                return
            data = query.data
            if not data.startswith("removewarn:"):
                await query.answer("Invalid callback.")
                return
            tg_id = int(data.split(":")[1])
            count = await self.db_manager.remove_warning(chat_id, tg_id)
            user_record = await self.db_manager.get_user_by_id(tg_id)
            username = (
                user_record.get("tg_username", str(tg_id))
                if user_record
                else str(tg_id)
            )
            await query.edit_message_text(
                f"✅ Removed one warning for @{username}. Now at {count}."
            )
        except Exception as e:
            logger.error(f"Error in removewarn_callback: {e}")
            try:
                await update.callback_query.answer(
                    "❌ Error removing warning.", show_alert=True
                )
            except Exception:
                pass
