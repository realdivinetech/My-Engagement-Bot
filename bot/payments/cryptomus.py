"""
Cryptomus payment gateway integration.
"""


import aiohttp
import hashlib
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
        """Generate request signature."""
        json_data = json.dumps(data, separators=(',', ':'))
        sign_string = json_data + self.api_key
        return hashlib.md5(sign_string.encode()).hexdigest()
    
    async def create_invoice(self, amount: float, currency: str,
                           order_id: str, description: str,
                           user_id: int) -> Dict:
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
                "additional_data": str(user_id)
            }
            
            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/payment",
                    json=data,
                    headers=headers
                ) as response:
                    result = await response.json()
                    
                    if result.get("state") == 0:
                        return {
                            "invoice_id": result["result"]["uuid"],
                            "payment_url": result["result"]["url"],
                            "status": "pending"
                        }
                    else:
                        logger.error(f"Cryptomus invoice creation failed: {result}")
                        return {"error": result.get("message", "Unknown error")}
        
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
            data = {
                "uuid": invoice_id,
                "merchant_id": self.merchant_id
            }
            
            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/payment/info",
                    json=data,
                    headers=headers
                ) as response:
                    result = await response.json()
                    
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
                            "fail": "failed"
                        }
                        payment_status = result["result"]["payment_status"]
                        return status_map.get(payment_status, "pending")
                    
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
            data = {
                "uuid": invoice_id,
                "merchant_id": self.merchant_id
            }
            
            headers = {
                "merchant": self.merchant_id,
                "sign": self._generate_signature(data),
                "Content-Type": "application/json"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/payment/info",
                    json=data,
                    headers=headers
                ) as response:
                    result = await response.json()
                    
                    if result.get("state") == 0:
                        return result["result"]
                    
                    return None
        
        except Exception as e:
            logger.error(f"Cryptomus details error: {e}")
            return None