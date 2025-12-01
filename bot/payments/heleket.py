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
        # Keep the existing base_url; update later if you have official docs
        self.base_url = "https://api.heleket.com/v1"

    async def create_invoice(
        self,
        amount: float,
        currency: str,
        order_id: str,
        description: str,
        user_id: int,
    ) -> Dict:
        """
        Create Heleket payment invoice.
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }

            data = {
                "shop_id": self.shop_id,
                "amount": amount,
                "currency": currency,
                "order_id": order_id,
                "description": description,
                "customer_id": str(user_id),
            }

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    try:
                        async with session.post(
                            f"{self.base_url}/invoices", json=data, headers=headers
                        ) as response:
                            if response.status != 200:
                                text = await response.text()
                                logger.error(
                                    f"Heleket non-200 response: {response.status} - {text}"
                                )
                                if attempt == 0:
                                    continue
                                return {"error": f"HTTP {response.status}"}

                            # Read raw text first, then attempt JSON parse so we never read body twice
                            raw = await response.text()
                            try:
                                result = json.loads(raw)
                            except JSONDecodeError:
                                logger.error(f"Heleket invalid JSON response: {raw}")
                                return {"error": "Invalid JSON from gateway"}

                            return {
                                "invoice_id": result.get("invoice_id"),
                                "payment_url": result.get("payment_url"),
                                "status": "pending",
                            }
                    except aiohttp.ClientError as e:
                        logger.warning(
                            f"Heleket request failed (attempt {attempt+1}): {e}"
                        )
                        if attempt == 0:
                            continue
                        return {"error": str(e)}

        except Exception as e:
            logger.error(f"Heleket API error: {e}")
            return {"error": str(e)}

    async def check_payment_status(self, invoice_id: str) -> str:
        """
        Check Heleket payment status with comprehensive mapping and error handling.
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }

            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    try:
                        async with session.get(
                            f"{self.base_url}/invoices/{invoice_id}", headers=headers
                        ) as response:
                            if response.status != 200:
                                text = await response.text()
                                logger.error(
                                    f"Heleket non-200 status: {response.status} - {text}"
                                )
                                if attempt == 0:
                                    continue
                                return "error"

                            try:
                                result = await response.json()
                            except Exception:
                                logger.error(
                                    "Heleket returned invalid JSON for status check"
                                )
                                return "error"

                            status = result.get("status", "unknown")
                            is_final = result.get("is_final", False)

                            if status in {"paid", "paid_over", "refund_paid"}:
                                return "completed"
                            elif status in {
                                "check",
                                "confirm_check",
                                "process",
                                "wrong_amount_waiting",
                            }:
                                return "pending"
                            elif status == "wrong_amount":
                                if result.get("no_further_payment_allowed", False):
                                    return "failed"
                                else:
                                    return "pending"
                            elif status in {
                                "fail",
                                "system_fail",
                                "refund_fail",
                                "locked",
                            }:
                                return "failed"
                            elif status == "refund_process":
                                # Active refund flow — treat as pending while it completes
                                return "pending"
                            elif status == "cancel" or is_final:
                                # Condition to distinguish expired or cancelled if possible
                                # Use cancelled if status is cancel, else expired if is_final True
                                if status == "cancel":
                                    return "cancelled"
                                else:
                                    return "expired"
                            else:
                                return "unknown"

                    except aiohttp.ClientError as e:
                        logger.warning(
                            f"Heleket status request failed (attempt {attempt+1}): {e}"
                        )
                        if attempt == 0:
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
