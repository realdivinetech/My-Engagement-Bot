"""
Heleket payment gateway integration.
"""

import aiohttp
import logging
import json
from json import JSONDecodeError
from typing import Dict, Optional
from .base_gateway import PaymentGateway

logger = logging.getLogger(__name__)


class HeleketGateway(PaymentGateway):
    """Heleket payment gateway implementation."""

    def __init__(self, api_key: str, shop_id: str):
        """
        Initialize Heleket gateway.

        Args:
            api_key: Heleket API key
            shop_id: Shop ID
        """
        self.api_key = api_key
        self.shop_id = shop_id
        self.base_url = "https://api.heleket.com/v1"

    async def create_invoice(
        self,
        amount: float,
        currency: str,
        order_id: str,
        description: str,
        user_id: int,
        url_callback: Optional[str] = None,
        url_success: Optional[str] = None,
        url_return: Optional[str] = None,
    ) -> Dict:
        try:
            amt_str = f"{float(amount):.2f}"
            data = {
                "amount": amt_str,
                "currency": currency,
                "order_id": order_id,
            }
            if description:
                data["additional_data"] = description
            if url_callback:
                data["url_callback"] = url_callback
            if url_success:
                data["url_success"] = url_success
            if url_return:
                data["url_return"] = url_return

            payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            b64 = __import__("base64").b64encode(payload.encode("utf-8"))
            import hashlib as _hashlib
            # Attempt order:
            # 0) md5(base64 + key)
            # 1) md5(key + base64)
            # 2) md5(base64 + key + merchant)
            def compute_sign(mode: int) -> str:
                if mode == 0:
                    return _hashlib.md5(b64 + self.api_key.encode("utf-8")).hexdigest()
                if mode == 1:
                    return _hashlib.md5(self.api_key.encode("utf-8") + b64).hexdigest()
                return _hashlib.md5(b64 + self.api_key.encode("utf-8") + self.shop_id.encode("utf-8")).hexdigest()
            sign_mode = 0
            headers = {"merchant": self.shop_id, "sign": compute_sign(sign_mode), "Content-Type": "application/json"}

            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(3):
                    try:
                        async with session.post(
                            f"{self.base_url}/payment", json=data, headers=headers
                        ) as response:
                            raw = await response.text()
                            if response.status != 200:
                                msg = None
                                try:
                                    obj = json.loads(raw)
                                    msg = obj.get("message") or (obj.get("error") or {}).get("message")
                                except Exception:
                                    msg = None
                                logger.error(f"Heleket non-200 response: {response.status} - {raw}")
                                if response.status == 401 and attempt < 2:
                                    sign_mode += 1
                                    headers["sign"] = compute_sign(sign_mode)
                                    continue
                                return {"error": (msg or f"HTTP {response.status}")}
                            try:
                                result = json.loads(raw)
                            except JSONDecodeError:
                                logger.error(f"Heleket invalid JSON response: {raw}")
                                return {"error": "Invalid JSON from gateway"}
                            rid = ((result.get("result") or {}).get("merchant_payment_uuid") or result.get("merchant_payment_uuid") or result.get("uuid") or result.get("invoice_id"))
                            pay_url = ((result.get("result") or {}).get("payment_url") or result.get("payment_url") or result.get("pay_url") or result.get("redirect_url"))
                            return {"invoice_id": rid, "payment_url": pay_url, "status": "pending"}
                    except aiohttp.ClientError as e:
                        logger.warning(f"Heleket request failed (attempt {attempt+1}): {e}")
                        if attempt < 2:
                            continue
                        return {"error": str(e)}
        except Exception as e:
            logger.error(f"Heleket API error: {e}")
            return {"error": str(e)}

    async def check_payment_status(self, invoice_id: str) -> str:
        try:
            data = {"merchant_payment_uuid": invoice_id}
            payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            b64 = __import__("base64").b64encode(payload.encode("utf-8"))
            import hashlib as _hashlib
            sign_primary = _hashlib.md5(b64 + self.api_key.encode("utf-8")).hexdigest()
            headers = {"merchant": self.shop_id, "sign": sign_primary, "Content-Type": "application/json"}

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(3):
                    try:
                        async with session.post(f"{self.base_url}/payment/information", json=data, headers=headers) as response:
                            raw = await response.text()
                            if response.status != 200:
                                logger.error(f"Heleket non-200 status: {response.status} - {raw}")
                                if response.status == 401 and attempt < 2:
                                    if attempt == 0:
                                        headers["sign"] = _hashlib.md5((b64 + self.api_key.encode("utf-8"))).hexdigest().upper()
                                    else:
                                        headers["sign"] = _hashlib.md5((b64 + self.api_key.encode("utf-8") + self.shop_id.encode("utf-8"))).hexdigest()
                                    continue
                                return "error"
                            try:
                                result = json.loads(raw)
                            except JSONDecodeError:
                                logger.error("Heleket returned invalid JSON for status check")
                                return "error"
                            status = (result.get("result") or {}).get("status") or result.get("status", "unknown")
                            is_final = (result.get("result") or {}).get("is_final") or result.get("is_final", False)
                            if status in {"paid", "paid_over", "refund_paid"}:
                                return "completed"
                            if status in {"confirm_check", "check", "process", "wrong_amount_waiting"}:
                                return "pending"
                            if status == "wrong_amount":
                                return "pending"
                            if status in {"fail", "system_fail", "refund_fail", "locked"}:
                                return "failed"
                            if status == "refund_process":
                                return "pending"
                            if status == "cancel" or is_final:
                                return "expired"
                            return "pending"
                    except aiohttp.ClientError as e:
                        logger.warning(f"Heleket status request failed (attempt {attempt+1}): {e}")
                        if attempt < 2:
                            continue
                        return "error"
        except Exception as e:
            logger.error(f"Heleket status check error: {e}", exc_info=True)
            return "error"

    async def get_payment_details(self, invoice_id: str) -> Optional[Dict]:
        """
        Get Heleket payment details.
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/invoices/{invoice_id}", headers=headers
                ) as response:
                    if response.status == 200:
                        return await response.json()

                    return None

        except Exception as e:
            logger.error(f"Heleket details error: {e}")
            return None
