"""
Payment management service.
"""


import logging
import uuid
from typing import Dict, Optional, List
from ..database.db_manager import DatabaseManager
from ..database.payment_config import PaymentConfigManager
from ..utils.constants import PAYMENT_PENDING, PAYMENT_COMPLETED, GATEWAY_CRYPTOMUS, GATEWAY_HELEKET
from .cryptomus import CryptomusGateway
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
        db_file_to_use = db_file if db_file else getattr(db, 'db_path', './data/bot.db')
        self.config_manager = PaymentConfigManager(db_file_to_use)
        
        # Gateways will be initialized on-demand with admin-configured credentials
        self._cryptomus = None
        self._heleket = None
    
    async def _get_gateway(self, gateway_name: str):
        """
        Get gateway instance by name with admin-configured credentials.
        
        Args:
            gateway_name: Gateway name (cryptomus/heleket)
            
        Returns:
            Gateway instance
            
        Raises:
            ValueError: If gateway not configured or invalid
        """
        # Get admin-configured credentials from database
        config = await self.config_manager.get_gateway_config(gateway_name)
        
        if not config:
            raise ValueError(f"Gateway '{gateway_name}' is not configured. Please use /setupgateway to configure it.")
        
        if not config.get('enabled'):
            raise ValueError(f"Gateway '{gateway_name}' is disabled. Please use /togglegateway to enable it.")
        
        # Initialize gateway with admin-configured credentials
        if gateway_name == GATEWAY_CRYPTOMUS:
            if not config.get('api_key') or not config.get('merchant_id'):
                raise ValueError(f"Cryptomus gateway is missing required credentials.")
            
            return CryptomusGateway(
                api_key=config['api_key'],
                merchant_id=config['merchant_id']
            )
        
        elif gateway_name == GATEWAY_HELEKET:
            if not config.get('api_key') or not config.get('shop_id'):
                raise ValueError(f"Heleket gateway is missing required credentials.")
            
            return HeleketGateway(
                api_key=config['api_key'],
                shop_id=config['shop_id']
            )
        
        else:
            raise ValueError(f"Unknown gateway: {gateway_name}")
    
    async def get_available_gateways(self) -> List[str]:
        """
        Get list of configured and enabled gateways.
        
        Returns:
            List of gateway names
        """
        gateways = []
        
        for gateway_name in [GATEWAY_CRYPTOMUS, GATEWAY_HELEKET]:
            if await self.config_manager.is_gateway_configured(gateway_name):
                gateways.append(gateway_name)
        
        return gateways
    
    async def create_payment(self, user_id: int, amount: float, 
                           gateway: str, purpose: str,
                           chat_id: Optional[int] = None) -> Dict:
        """
        Create a new payment.
        
        Args:
            user_id: User ID
            amount: Payment amount
            gateway: Gateway name (cryptomus/heleket)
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
                    "error": "No payment gateways configured. Please contact admin to set up payment gateways using /setupgateway."
                }
            
            if gateway not in available_gateways:
                return {
                    "success": False,
                    "error": f"Gateway '{gateway}' is not available. Available gateways: {', '.join(available_gateways)}"
                }
            
            # Generate unique order ID
            order_id = f"ENG-{uuid.uuid4().hex[:16].upper()}"
            
            # Create invoice via gateway
            gateway_obj = await self._get_gateway(gateway)
            result = await gateway_obj.create_invoice(
                amount=amount,
                currency="USD",
                order_id=order_id,
                description=purpose,
                user_id=user_id
            )
            
            if "error" in result:
                return {"success": False, "error": result["error"]}
            
            # Store in database
            payment_id = await self.db.create_payment(
                user_id=user_id,
                amount=amount,
                gateway=gateway,
                invoice_id=result["invoice_id"],
                purpose=purpose,
                chat_id=chat_id
            )
            
            logger.info(f"Created payment {payment_id} for user {user_id}, amount ${amount}")
            
            return {
                "success": True,
                "payment_id": payment_id,
                "invoice_id": result["invoice_id"],
                "payment_url": result["payment_url"]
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
            logger.error(f"Payment check error: {e}")
            return PAYMENT_PENDING
    
    async def get_pending_payments(self, user_id: int) -> List[Dict]:
        """
        Get user's pending payments.
        
        Args:
            user_id: User ID
            
        Returns:
            List of payment dicts
        """
        return await self.db.get_pending_payments(user_id)
    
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
        
        # Return payment details for further processing
        # (unban logic will be in ban service)
        return {"invoice_id": invoice_id, "status": PAYMENT_COMPLETED}

    async def check_payment_status(self, payment_identifier: str) -> Dict:
        """
        Higher-level check that accepts either a payment DB id or an invoice id.

        Attempts to resolve the provided identifier to an invoice and gateway,
        then checks the gateway for status and processes completion if finished.

        Returns a dict with at least a 'status' key (e.g. {'status': 'completed'}).
        """
        try:
            # If db exposes get_payment, try to resolve identifier as payment id
            invoice_id = None
            gateway = None

            get_payment = getattr(self.db, 'get_payment', None)
            if get_payment:
                try:
                    payment = await get_payment(payment_identifier)
                    if payment:
                        invoice_id = payment.get('invoice_id')
                        gateway = payment.get('gateway')
                except Exception:
                    # Not a DB id or lookup failed; fall back
                    invoice_id = None

            # If we still don't have invoice_id, assume identifier is the invoice id
            if not invoice_id:
                invoice_id = payment_identifier

            # If gateway is known, check directly
            if gateway:
                status = await self.check_payment(invoice_id, gateway)
                if status == PAYMENT_COMPLETED:
                    await self.process_payment_completion(invoice_id)
                return {'status': status, 'invoice_id': invoice_id, 'gateway': gateway}

            # Otherwise try available gateways
            for g in [GATEWAY_CRYPTOMUS, GATEWAY_HELEKET]:
                try:
                    status = await self.check_payment(invoice_id, g)
                    if status == PAYMENT_COMPLETED:
                        await self.process_payment_completion(invoice_id)
                        return {'status': status, 'invoice_id': invoice_id, 'gateway': g}
                    # If gateway responded but not completed, return its status
                    return {'status': status, 'invoice_id': invoice_id, 'gateway': g}
                except Exception:
                    # Try next gateway
                    continue

            return {'status': PAYMENT_PENDING, 'invoice_id': invoice_id}

        except Exception as e:
            logger.error(f"Error in check_payment_status wrapper: {e}")
            return {'status': PAYMENT_PENDING}