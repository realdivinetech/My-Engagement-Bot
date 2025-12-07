"""
Payment management service.
"""
import logging
import uuid
from typing import Dict, Optional, List
from ..database.db_manager import DatabaseManager
from ..database.payment_config import PaymentConfigManager
import config
import os
from ..utils.constants import (
    PAYMENT_PENDING,
    PAYMENT_COMPLETED,
    GATEWAY_HELEKET,
)
from .heleket import HeleketGateway

logger = logging.getLogger(__name__)


class PaymentService:
    """Manages payment operations."""

    def __init__(self, db: DatabaseManager, db_file: Optional[str] = None):
        """
        Initialize payment service.

        Args:
            db: Database manager instance
            db_file: Optional path to database file for payment config. If not provided,
                     falls back to `db.db_path` when available.
        """
        self.db = db
        # Prefer explicit db_file; otherwise use DatabaseManager.db_path if present
        db_file_to_use = db_file if db_file else getattr(db, "db_path", "./data/bot.db")
        self.config_manager = PaymentConfigManager(db_file_to_use)

        # Gateways will be initialized on-demand with admin-configured credentials
        self._heleket = None

    async def _get_gateway(self, gateway_name: str):
        """
        Get gateway instance by name with admin-configured credentials.

        Args:
            gateway_name: Gateway name (heleket)

        Returns:
            Gateway instance

        Raises:
            ValueError: If gateway not configured or invalid
        """
        # Centralized config: prefer env for Heleket
        if gateway_name == GATEWAY_HELEKET:
            api_key = (os.getenv("HELEKET_API_KEY") or getattr(config, "HELEKET_API_KEY", "")).strip()
            shop_id = (
                (os.getenv("HELEKET_MERCHANT_ID") or getattr(config, "HELEKET_MERCHANT_ID", "") or os.getenv("HELEKET_SHOP_ID") or getattr(config, "HELEKET_SHOP_ID", "")).strip()
            )
            if not api_key or not shop_id:
                raise ValueError(
                    "Heleket gateway is not configured. Set HELEKET_API_KEY and HELEKET_SHOP_ID (or HELEKET_MERCHANT_ID) in .env."
                )
            return HeleketGateway(api_key=api_key, shop_id=shop_id)
        else:
            raise ValueError(f"Unknown gateway: {gateway_name}")

    async def get_available_gateways(self) -> List[str]:
        """
        Get list of configured and enabled gateways.

        Returns:
            List of gateway names
        """
        # Only Heleket via env for production
        gateways: List[str] = []
        api_key = (os.getenv("HELEKET_API_KEY") or getattr(config, "HELEKET_API_KEY", "")).strip()
        shop_id = (
            (os.getenv("HELEKET_MERCHANT_ID") or getattr(config, "HELEKET_MERCHANT_ID", "") or os.getenv("HELEKET_SHOP_ID") or getattr(config, "HELEKET_SHOP_ID", "")).strip()
        )
        if api_key and shop_id:
            gateways.append(GATEWAY_HELEKET)
        return gateways

    async def create_payment(
        self,
        user_id: int,
        amount: float,
        gateway: str,
        purpose: str,
        chat_id: Optional[int] = None,
    ) -> Dict:
        """
        Create a new payment.

        Args:
            user_id: User ID
            amount: Payment amount
            gateway: Gateway name (heleket)
            purpose: Payment purpose
            chat_id: Optional chat ID

        Returns:
            Dict with payment_id, invoice_id, payment_url
        """
        try:
            # Check if gateway is configured
            available_gateways = await self.get_available_gateways()

            if not available_gateways:
                return {
                    "success": False,
                    "error": "No payment gateway configured. Set HELEKET_API_KEY and HELEKET_SHOP_ID in .env.",
                }

            if gateway not in available_gateways:
                return {
                    "success": False,
                    "error": f"Gateway '{gateway}' is not available. Use: {', '.join(available_gateways) or 'heleket'}",
                }

            # Generate unique order ID
            order_id = f"ENG-{uuid.uuid4().hex[:16].upper()}"

            # Create invoice via gateway
            gateway_obj = await self._get_gateway(gateway)
            used_shop_id = (
                os.getenv("HELEKET_MERCHANT_ID")
                or getattr(config, "HELEKET_MERCHANT_ID", "")
                or os.getenv("HELEKET_SHOP_ID")
                or getattr(config, "HELEKET_SHOP_ID", "")
            )
            url_cb = None
            try:
                base = os.getenv("WEBHOOK_URL") or getattr(config, "WEBHOOK_URL", "")
                if base and chat_id:
                    url_cb = f"{base.rstrip('/')}/payments/heleket/{chat_id}"
            except Exception:
                url_cb = None
            result = await gateway_obj.create_invoice(
                amount=amount,
                currency="USD",
                order_id=order_id,
                description=purpose,
                user_id=user_id,
                url_callback=url_cb,
            )

            if "error" in result:
                return {"success": False, "error": result["error"], "used_shop_id": used_shop_id}

            # Store in database
            # Keep payment URL in metadata so users can retrieve it later
            import json as _json
            metadata_obj = {"payment_url": result.get("payment_url")}
            metadata_str = None
            try:
                metadata_str = _json.dumps(metadata_obj, separators=(",", ":"))
            except Exception:
                metadata_str = None
            payment_id = await self.db.create_payment(
                user_id=user_id,
                amount=amount,
                gateway=gateway,
                invoice_id=result["invoice_id"],
                purpose=purpose,
                chat_id=chat_id,
                metadata=metadata_str,
            )

            logger.info(
                f"Created payment {payment_id} for user {user_id}, amount ${amount}"
            )

            return {
                "success": True,
                "payment_id": payment_id,
                "invoice_id": result["invoice_id"],
                "payment_url": result["payment_url"],
                "used_shop_id": used_shop_id,
            }

        except ValueError as e:
            logger.error(f"Payment creation error: {e}")
            return {"success": False, "error": str(e)}

        except Exception as e:
            logger.error(f"Payment creation error: {e}")
            return {"success": False, "error": str(e)}

    async def check_payment(self, invoice_id: str, gateway: str) -> str:
        """
        Check payment status.

        Args:
            invoice_id: Invoice ID
            gateway: Gateway name

        Returns:
            Status string
        """
        try:
            gateway_obj = await self._get_gateway(gateway)
            status = await gateway_obj.check_payment_status(invoice_id)

            # Update database
            await self.db.update_payment_status(invoice_id, status)

            return status

        except Exception as e:
            logger.exception(f"Payment check error: {e}")
            raise

    async def get_pending_payments(self, user_id: int) -> List[Dict]:
        """
        Get user's pending payments.
        """
        return await self.db.get_pending_payments_for_user(user_id)

    async def check_payment_status(self, identifier: str) -> Dict:
        """
        Check payment status by payment id or invoice id.

        Returns a dict with keys: status, gateway, invoice_id, payment_id.
        """
        try:
            # Prefer DB record
            record = await self.db.get_payment_by_identifier(identifier)
            invoice_id = None
            gateway = None
            if record:
                invoice_id = record.get("invoice_id")
                gateway = record.get("gateway")
            else:
                invoice_id = identifier

            if gateway:
                status = await self.check_payment(invoice_id, gateway)
                return {
                    "status": status,
                    "gateway": gateway,
                    "invoice_id": invoice_id,
                    "payment_id": (record or {}).get("id"),
                }

            # Try Heleket only
            for g in [GATEWAY_HELEKET]:
                try:
                    status = await self.check_payment(invoice_id, g)
                    if status in {PAYMENT_COMPLETED, PAYMENT_PENDING, PAYMENT_FAILED, "expired", "paid", "success"}:
                        return {"status": status, "invoice_id": invoice_id, "gateway": g}
                    else:
                        continue
                except Exception as e:
                    logger.debug(f"Gateway {g} lookup failed for {invoice_id}: {e}")
                    continue

            return {"status": PAYMENT_PENDING, "invoice_id": invoice_id}
        except Exception as e:
            logger.exception(f"Payment status check error: {e}")
            return {"status": PAYMENT_PENDING}

    async def process_payment_completion(self, invoice_id: str) -> Optional[Dict]:
        """
        Process completed payment and trigger actions.

        Args:
            invoice_id: Invoice ID

        Returns:
            Payment details dict
        """
        # This will be called when payment is confirmed
        # Will trigger unban, send invite link, etc.
        logger.info(f"Processing payment completion for invoice {invoice_id}")

        # Update status
        await self.db.update_payment_status(invoice_id, PAYMENT_COMPLETED)

        # Credit balances per purpose
        try:
            record = await self.db.get_payment_by_identifier(invoice_id)
            amount = float(record.get("amount", 0)) if record else 0.0
            fee_pct = float(os.getenv("PLATFORM_FEE_PERCENT", getattr(config, "PLATFORM_FEE_PERCENT", 0.05)))
            net_amount = round(amount * (1.0 - fee_pct), 2)
            purpose = (record or {}).get("purpose") or "payment"
            user_id = (record or {}).get("user_id")
            chat_id = (record or {}).get("chat_id")
            admin_id = (config.ADMIN_IDS[0] if getattr(config, "ADMIN_IDS", []) else None)
            if purpose == "add_funds":
                # Add funds to user's balance
                if user_id and amount > 0:
                    await self.db.update_user_balance(user_id, amount, reason="add_funds", metadata=f"invoice:{invoice_id}")
            elif purpose == "drop_permission":
                if chat_id and user_id:
                    await self.db.grant_paid_drop_permission(int(chat_id), int(user_id), 1)
                # Credit group balance
                try:
                    await self.db.update_group_balance(int(chat_id), net_amount, reason="drop_permission", metadata=f"invoice:{invoice_id}")
                except Exception:
                    pass
            elif purpose == "group_subscription":
                if chat_id:
                    await self.db.activate_group_subscription(int(chat_id), months=1)
            elif purpose == "custom_bot_fee":
                if user_id:
                    try:
                        latest = await self.db.get_latest_custom_bot_request(int(user_id))
                        if latest and latest.get("status") != "paid":
                            await self.db.set_custom_bot_request_status(int(latest.get("id")), "paid")
                    except Exception:
                        pass
            elif purpose == "unmute_fine":
                try:
                    if chat_id and net_amount > 0:
                        await self.db.update_group_balance(int(chat_id), net_amount, reason="unmute_fine", metadata=f"invoice:{invoice_id}")
                except Exception:
                    pass
            elif purpose == "fine":
                try:
                    if chat_id and net_amount > 0:
                        await self.db.update_group_balance(int(chat_id), net_amount, reason="fine", metadata=f"invoice:{invoice_id}")
                except Exception:
                    pass
            elif purpose == "add_group_funds":
                try:
                    if chat_id and amount > 0:
                        await self.db.update_group_balance(int(chat_id), amount, reason="add_group_funds", metadata=f"invoice:{invoice_id}")
                except Exception:
                    pass
            else:
                # Credit admin with net amount
                if admin_id and net_amount > 0:
                    await self.db.update_admin_balance(admin_id, net_amount, reason=purpose, metadata=f"invoice:{invoice_id}")
        except Exception as e:
            logger.error(f"Error crediting admin balance for {invoice_id}: {e}")

    async def process_balance_charge(self, user_id: int, amount: float, chat_id: Optional[int], purpose: str) -> Dict:
        """
        Charge user's internal balance for a purpose and credit admin net amount.
        Creates a completed payment record with a synthetic invoice id.
        """
        try:
            # Check user balance
            current = await self.db.get_user_balance(user_id)
            if current < amount:
                return {"success": False, "error": f"Insufficient balance (${current:.2f} available)"}
            # Deduct user's balance
            await self.db.update_user_balance(user_id, -amount, reason=f"charge:{purpose}", metadata=f"chat:{chat_id or 'n/a'}")
            # Create payment record and mark completed
            import uuid as _uuid
            invoice_id = f"BAL-{_uuid.uuid4().hex[:12].upper()}"
            pid = await self.db.create_payment(user_id=user_id, amount=amount, gateway="balance", invoice_id=invoice_id, purpose=purpose, chat_id=chat_id, metadata=None)
            await self.db.update_payment_status(invoice_id, PAYMENT_COMPLETED)
            if purpose == "drop_permission" and chat_id:
                await self.db.grant_paid_drop_permission(int(chat_id), int(user_id), 1)
            # Credit admin net amount
            fee_pct = float(os.getenv("PLATFORM_FEE_PERCENT", getattr(config, "PLATFORM_FEE_PERCENT", 0.05)))
            net_amount = round(amount * (1.0 - fee_pct), 2)
            admin_id = (config.ADMIN_IDS[0] if getattr(config, "ADMIN_IDS", []) else None)
            if admin_id and net_amount > 0:
                await self.db.update_admin_balance(admin_id, net_amount, reason=purpose, metadata=f"invoice:{invoice_id}")
            return {"success": True, "payment_id": pid, "invoice_id": invoice_id}
        except Exception as e:
            logger.error(f"Error processing balance charge: {e}")
            return {"success": False, "error": str(e)}

    async def create_payout(self, admin_id: int, amount: float, wallet: str, currency: str = "USDT", network: Optional[str] = None) -> Dict:
        try:
            payout_key = (os.getenv("HELEKET_PAYOUT_API_KEY") or getattr(config, "HELEKET_PAYOUT_API_KEY", "")).strip()
            api_key = (payout_key or os.getenv("HELEKET_API_KEY") or getattr(config, "HELEKET_API_KEY", "")).strip()
            shop_id = (
                (os.getenv("HELEKET_MERCHANT_ID") or getattr(config, "HELEKET_MERCHANT_ID", "") or os.getenv("HELEKET_SHOP_ID") or getattr(config, "HELEKET_SHOP_ID", "")).strip()
            )
            if not api_key or not shop_id:
                return {"success": False, "error": "Heleket credentials missing (HELEKET_API_KEY/HELEKET_SHOP_ID)"}
            # Build JSON exactly as sent in the request body to avoid signature mismatches
            payload_obj = {
                "amount": f"{amount}",
                "currency": currency,
                "wallet": wallet,
            }
            if network:
                payload_obj["network"] = str(network).upper()
            import base64
            import hashlib
            import aiohttp
            import json as _json
            payload_str = _json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False)
            b64 = base64.b64encode(payload_str.encode("utf-8")).decode("ascii")
            sign = hashlib.md5((b64 + api_key).encode("utf-8")).hexdigest()
            headers = {"merchant": shop_id, "sign": sign, "Content-Type": "application/json"}
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                # Optional debug logging without exposing secrets
                if (os.getenv("HELEKET_DEBUG") or "").strip() in {"1", "true", "True"}:
                    try:
                        import logging as _logging
                        _logging.getLogger(__name__).debug(
                            f"Heleket payout payload_len={len(payload_str)} b64_preview={b64[:32]} sign_preview={sign[:12]}"
                        )
                    except Exception:
                        pass
                # Send EXACT payload string to match signature
                async with session.post("https://api.heleket.com/v1/payout/create", data=payload_str, headers=headers) as resp:
                    raw = await resp.text()
                    if resp.status != 200:
                        return {"success": False, "error": f"HTTP {resp.status}", "raw": raw[:300]}
                    try:
                        data = _json.loads(raw)
                    except Exception:
                        return {"success": False, "error": "Invalid JSON"}
                    rid = (data.get("result") or {}).get("uuid") or data.get("uuid")
                    status = (data.get("result") or {}).get("status") or data.get("status") or "processing"
                    tx_id = (data.get("result") or {}).get("txid") or data.get("txid")
                    return {"success": True, "payout_id": rid, "status": status, "tx_id": tx_id}
        except Exception as e:
            logger.error(f"Error creating payout: {e}")
            return {"success": False, "error": str(e)}

    async def check_payout_status(self, payout_id: int) -> Dict:
        try:
            import aiosqlite
            import json as _json
            import base64
            import hashlib
            import aiohttp
            payout_key = (os.getenv("HELEKET_PAYOUT_API_KEY") or getattr(config, "HELEKET_PAYOUT_API_KEY", "")).strip()
            api_key = (payout_key or os.getenv("HELEKET_API_KEY") or getattr(config, "HELEKET_API_KEY", "")).strip()
            shop_id = (
                (os.getenv("HELEKET_MERCHANT_ID") or getattr(config, "HELEKET_MERCHANT_ID", "") or os.getenv("HELEKET_SHOP_ID") or getattr(config, "HELEKET_SHOP_ID", "")).strip()
            )
            if not api_key or not shop_id:
                return {"success": False, "error": "Heleket credentials missing"}
            ext_id = None
            current_status = None
            tx_id = None
            async with aiosqlite.connect(self.db.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute("SELECT external_id, status, tx_id FROM payouts WHERE id = ?", (payout_id,)) as cur:
                    row = await cur.fetchone()
                    if row:
                        ext_id = row["external_id"]
                        current_status = row["status"]
                        tx_id = row["tx_id"]
            if not ext_id:
                return {"success": True, "status": current_status or "pending", "tx_id": tx_id}
            payload_obj = {"uuid": ext_id}
            payload_str = _json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False)
            b64 = base64.b64encode(payload_str.encode("utf-8")).decode("ascii")
            sign = hashlib.md5((b64 + api_key).encode("utf-8")).hexdigest()
            headers = {"merchant": shop_id, "sign": sign, "Content-Type": "application/json"}
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for ep in ("/v1/payout/info", "/v1/payout/information"):
                    async with session.post(f"https://api.heleket.com{ep}", data=payload_str, headers=headers) as resp:
                        raw = await resp.text()
                        if resp.status != 200:
                            continue
                        try:
                            data = _json.loads(raw)
                        except Exception:
                            return {"success": False, "error": "Invalid JSON"}
                        status = (data.get("result") or {}).get("status") or data.get("status")
                        is_final = (status in {"paid", "fail", "cancel", "system_fail"})
                        await self.db.update_payout_status(payout_id, status or (current_status or "pending"))
                        return {"success": True, "status": status or "unknown", "final": is_final}
                return {"success": False, "error": "HTTP non-200", "raw": raw[:300] if 'raw' in locals() else None}
        except Exception as e:
            logger.error(f"Error checking payout status: {e}")
            return {"success": False, "error": str(e)}

