"""
Cryptomus payment gateway integration.
"""

import aiohttp
import hashlib
import base64
import json
import logging
from typing import Dict, Optional
from .base_gateway import PaymentGateway

logger = logging.getLogger(__name__)


class CryptomusGateway(PaymentGateway):
    """Cryptomus payment gateway implementation."""

    def __init__(self, api_key: str, merchant_id: str):
        """
        Initialize Cryptomus gateway.

        Args:
            api_key: Cryptomus API key
            merchant_id: Merchant ID
        """
        self.api_key = api_key
        self.merchant_id = merchant_id
        self.base_url = "https://api.cryptomus.com/v1"

    def _generate_signature(self, data: Dict) -> str:
        """Generate request signature (md5(base64(json) + api_key))."""
        json_data = json.dumps(data, separators=(",", ":"))
        encoded = base64.b64encode(json_data.encode()).decode()
        sign_string = encoded + self.api_key
        try:
            return hashlib.md5(sign_string.encode(), usedforsecurity=False).hexdigest()
        except TypeError:
            # usedforsecurity may not be available on non-FIPS builds
            return hashlib.md5(sign_string.encode()).hexdigest()

    async def create_invoice(
        self,
        amount: float,
        currency: str,
        order_id: str,
        description: str,
        user_id: int,
    ) -> Dict:
        """
        Create Cryptomus payment invoice.

        Args:
            amount: Payment amount
            currency: Currency code (USD, EUR, etc.)
            order_id: Unique order ID
            description: Payment description
            user_id: User ID

        Returns:
            Dict with invoice_id, payment_url
        """
        try:
            data = {
                "amount": str(amount),
                "currency": currency,
                "order_id": order_id,
                "merchant_id": self.merchant_id,
                "description": description,
                "additional_data": str(user_id),
            }

            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json",
            }

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                # Do a single POST for invoice creation. Add an Idempotency-Key header derived
                # from the order_id so repeated requests from callers (retries) are idempotent
                # on the gateway side when supported.
                headers["Idempotency-Key"] = str(order_id)

                try:
                    async with session.post(
                        f"{self.base_url}/payment", json=data, headers=headers
                    ) as response:
                        if response.status != 200:
                            text = await response.text()
                            logger.error(
                                f"Cryptomus non-200 response: {response.status} - {text}"
                            )
                            return {"error": f"HTTP {response.status}"}

                        try:
                            result = await response.json()
                        except Exception:
                            text = await response.text()
                            logger.error(f"Cryptomus invalid JSON response: {text}")
                            return {"error": "Invalid JSON from gateway"}

                        if result.get("state") == 0:
                            return {
                                "invoice_id": result["result"]["uuid"],
                                "payment_url": result["result"]["url"],
                                "status": "pending",
                            }
                        else:
                            logger.error(f"Cryptomus invoice creation failed: {result}")
                            return {"error": result.get("message", "Unknown error")}
                except aiohttp.ClientError as e:
                    logger.warning(f"Cryptomus request failed: {e}")
                    return {"error": str(e)}

        except Exception as e:
            logger.error(f"Cryptomus API error: {e}")
            return {"error": str(e)}

    async def check_payment_status(self, invoice_id: str) -> str:
        """
        Check Cryptomus payment status.

        Args:
            invoice_id: Invoice UUID

        Returns:
            Status: pending, completed, failed, expired
        """
        try:
            data = {"uuid": invoice_id, "merchant_id": self.merchant_id}

            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json",
            }

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    try:
                        async with session.post(
                            f"{self.base_url}/payment/info", json=data, headers=headers
                        ) as response:
                            if response.status != 200:
                                text = await response.text()
                                logger.error(
                                    f"Cryptomus non-200 status: {response.status} - {text}"
                                )
                                if attempt == 0:
                                    continue
                                return "pending"

                            try:
                                result = await response.json()
                            except Exception:
                                logger.error(
                                    "Cryptomus returned invalid JSON for status check"
                                )
                                return "pending"

                            if result.get("state") == 0:
                                status_map = {
                                    "paid": "completed",
                                    "paid_over": "completed",
                                    "process": "processing",
                                    "confirm_check": "processing",
                                    "wrong_amount": "failed",
                                    "cancel": "failed",
                                    "system_fail": "failed",
                                    "refund_process": "failed",
                                    "refund_fail": "failed",
                                    "refund_paid": "failed",
                                    "fail": "failed",
                                    "expired": "expired",
                                }
                                payment_status = result["result"].get("payment_status")
                                return status_map.get(payment_status, "pending")

                            return "pending"
                    except aiohttp.ClientError as e:
                        logger.warning(
                            f"Cryptomus status request failed (attempt {attempt+1}): {e}"
                        )
                        if attempt == 0:
                            continue
                        return "pending"

        except Exception as e:
            logger.error(f"Cryptomus status check error: {e}")
            return "pending"

    async def get_payment_details(self, invoice_id: str) -> Optional[Dict]:
        """
        Get Cryptomus payment details.

        Args:
            invoice_id: Invoice UUID

        Returns:
            Payment details dict
        """
        try:
            data = {"uuid": invoice_id, "merchant_id": self.merchant_id}

            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json",
            }

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    try:
                        async with session.post(
                            f"{self.base_url}/payment/info", json=data, headers=headers
                        ) as response:
                            if response.status != 200:
                                text = await response.text()
                                logger.error(
                                    f"Cryptomus non-200 status: {response.status} - {text}"
                                )
                                if attempt == 0:
                                    continue
                                return None

                            try:
                                result = await response.json()
                            except Exception:
                                logger.error(
                                    "Cryptomus returned invalid JSON for details request"
                                )
                                return None

                            if result.get("state") == 0:
                                return result["result"]

                            return None
                    except aiohttp.ClientError as e:
                        logger.warning(
                            f"Cryptomus details request failed (attempt {attempt+1}): {e}"
                        )
                        if attempt == 0:
                            continue
                        return None

        except Exception as e:
            logger.error(f"Cryptomus details error: {e}")
            return None
