"""
Base payment gateway interface.
"""


from abc import ABC, abstractmethod
from typing import Dict, Optional


class PaymentGateway(ABC):
    """Abstract base class for payment gateways."""
    
    @abstractmethod
    async def create_invoice(self, amount: float, currency: str,
                           order_id: str, description: str,
                           user_id: int) -> Dict:
        """
        Create a payment invoice.
        
        Args:
            amount: Payment amount
            currency: Currency code
            order_id: Unique order ID
            description: Payment description
            user_id: User ID
            
        Returns:
            Dict with invoice_id, payment_url, etc.
        """
        pass
    
    @abstractmethod
    async def check_payment_status(self, invoice_id: str) -> str:
        """
        Check payment status.
        
        Args:
            invoice_id: Invoice ID
            
        Returns:
            Status string (pending, completed, failed, expired)
        """
        pass
    
    @abstractmethod
    async def get_payment_details(self, invoice_id: str) -> Optional[Dict]:
        """
        Get payment details.
        
        Args:
            invoice_id: Invoice ID
            
        Returns:
            Payment details dict or None
        """
        pass