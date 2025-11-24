"""
Helket payment gateway integration.
"""


import aiohttp
import logging
from typing import Dict, Optional
from .base_gateway import PaymentGateway

logger = logging.getLogger(__name__)


class HelketGateway(PaymentGateway):
    """Helket payment gateway implementation."""
    
    def __init__(self, api_key: str, shop_id: str):
        """
        Initialize Helket gateway.
        
        Args:
            api_key: Helket API key
            shop_id: Shop ID
        """
        self.api_key = api_key
        self.shop_id = shop_id
        self.base_url = "https://api.helket.com/v1"
    
    async def create_invoice(self, amount: float, currency: str,
                           order_id: str, description: str,
                           user_id: int) -> Dict:
        """
        Create Helket payment invoice.
        
        Args:
            amount: Payment amount
            currency: Currency code
            order_id: Unique order ID
            description: Payment description
            user_id: User ID
            
        Returns:
            Dict with invoice_id, payment_url
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            
            data = {
                "shop_id": self.shop_id,
                "amount": amount,
                "currency": currency,
                "order_id": order_id,
                "description": description,
                "customer_id": str(user_id)
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/invoices",
                    json=data,
                    headers=headers
                ) as response:
                    result = await response.json()
                    
                    if response.status == 200:
                        return {
                            "invoice_id": result["invoice_id"],
                            "payment_url": result["payment_url"],
                            "status": "pending"
                        }
                    else:
                        logger.error(f"Helket invoice creation failed: {result}")
                        return {"error": result.get("message", "Unknown error")}
        
        except Exception as e:
            logger.error(f"Helket API error: {e}")
            return {"error": str(e)}
    
    async def check_payment_status(self, invoice_id: str) -> str:
        """
        Check Helket payment status.
        
        Args:
            invoice_id: Invoice ID
            
        Returns:
            Status: pending, completed, failed, expired
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/invoices/{invoice_id}",
                    headers=headers
                ) as response:
                    result = await response.json()
                    
                    if response.status == 200:
                        status_map = {
                            "paid": "completed",
                            "pending": "pending",
                            "processing": "processing",
                            "failed": "failed",
                            "expired": "expired",
                            "cancelled": "failed"
                        }
                        return status_map.get(result.get("status"), "pending")
                    
                    return "pending"
        
        except Exception as e:
            logger.error(f"Helket status check error: {e}")
            return "pending"
    
    async def get_payment_details(self, invoice_id: str) -> Optional[Dict]:
        """
        Get Helket payment details.
        
        Args:
            invoice_id: Invoice ID
            
        Returns:
            Payment details dict
        """
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/invoices/{invoice_id}",
                    headers=headers
                ) as response:
                    if response.status == 200:
                        return await response.json()
                    
                    return None
        
        except Exception as e:
            logger.error(f"Helket details error: {e}")
            return None