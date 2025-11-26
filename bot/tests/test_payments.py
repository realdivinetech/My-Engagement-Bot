"""
Tests for payment functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
from bot.payments.payment_service import PaymentService
from bot.payments.cryptomus import CryptomusGateway
from bot.payments.heleket import HeleketGateway
from bot.database.db_manager import DatabaseManager


class TestPaymentService:
    """Test cases for PaymentService."""
    
    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock()
    
    @pytest.fixture
    def mock_cryptomus(self):
        """Create mock Cryptomus gateway."""
        return AsyncMock(spec=CryptomusGateway)
    
    @pytest.fixture
    def mock_heleket(self):
        """Create mock Heleket gateway."""
        return AsyncMock(spec=HeleketGateway)
    
    @pytest.fixture
    def payment_service(self, mock_db_manager):
        """Create PaymentService instance with mock dependencies."""
        return PaymentService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_create_payment_success(self, payment_service, mock_db_manager, mock_cryptomus):
        """Test successful payment creation."""
        # Arrange
        user_id = 123456789
        chat_id = -1001234567890
        amount = 5.00
        gateway = 'cryptomus'
        purpose = 'fine'
        
        mock_gateway_response = {
            'success': True,
            'payment_id': 'crypto_123',
            'payment_url': 'https://cryptomus.com/pay/123',
            'status': 'pending'
        }
        
        with patch.object(payment_service, 'get_available_gateways', return_value=['cryptomus']):
            with patch.object(payment_service, '_get_gateway', return_value=mock_cryptomus):
                mock_cryptomus.create_invoice.return_value = {
                    'invoice_id': 'crypto_123',
                    'payment_url': 'https://cryptomus.com/pay/123',
                    'status': 'pending'
                }
                mock_db_manager.create_payment.return_value = 'payment_123'
            
            # Act
                result = await payment_service.create_payment(user_id, amount, gateway, purpose, chat_id)
            
            # Assert
                assert result['success'] is True
                assert result['payment_id'] == 'payment_123'
                assert result['invoice_id'] == 'crypto_123'
                assert result['payment_url'] == 'https://cryptomus.com/pay/123'
                mock_cryptomus.create_invoice.assert_called_once()
                mock_db_manager.create_payment.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_create_payment_invalid_gateway(self, payment_service, mock_db_manager):
        """Test payment creation with invalid gateway."""
        # Arrange
        user_id = 123456789
        chat_id = -1001234567890
        amount = 5.00
        gateway = 'invalid_gateway'
        purpose = 'fine'
        
        # Act
        with patch.object(payment_service, 'get_available_gateways', return_value=['cryptomus']):
            result = await payment_service.create_payment(user_id, amount, gateway, purpose, chat_id)
        
        # Assert
        assert result['success'] is False
        assert 'error' in result
        mock_db_manager.create_payment.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_check_payment_status_completed(self, payment_service, mock_db_manager, mock_cryptomus):
        """Test checking payment status - completed."""
        # Arrange
        payment_id = 'payment_123'
        
        mock_payment_data = {
            'payment_id': payment_id,
            'gateway': 'cryptomus',
            'gateway_payment_id': 'crypto_123',
            'status': 'pending'
        }
        
        mock_gateway_response = {
            'status': 'completed',
            'amount_paid': 5.00,
            'transaction_id': 'tx_123'
        }
        
        mock_db_manager.get_payment.return_value = mock_payment_data
        
        with patch.object(payment_service, '_get_gateway', return_value=mock_cryptomus):
            mock_cryptomus.check_payment_status.return_value = 'completed'
            mock_db_manager.update_payment_status.return_value = True
            
            # Act
            result = await payment_service.check_payment_status(payment_id)
            
            # Assert
            assert result['status'] == 'completed'
            assert mock_db_manager.update_payment_status.call_count >= 1
    
    @pytest.mark.asyncio
    async def test_check_payment_status_not_found(self, payment_service, mock_db_manager):
        """Test checking payment status - payment not found."""
        # Arrange
        payment_id = 'nonexistent_payment'
        mock_db_manager.get_payment.return_value = None
        
        # Act
        result = await payment_service.check_payment_status(payment_id)
        
        # Assert
        assert result['status'] in ['pending', 'not_found']


class TestCryptomusGateway:
    """Test cases for CryptomusGateway."""
    
    @pytest.fixture
    def cryptomus_gateway(self):
        """Create CryptomusGateway instance."""
        return CryptomusGateway(
            api_key='test_api_key',
            merchant_id='test_merchant'
        )
    
    @pytest.mark.asyncio
    async def test_create_payment_success(self, cryptomus_gateway):
        """Test successful payment creation with Cryptomus."""
        # Arrange
        payment_data = {
            'amount': 5.00,
            'currency': 'USD',
            'order_id': 'order_123'
        }
        
        mock_response = {
            'state': 0,
            'result': {
                'uuid': 'crypto_payment_123',
                'url': 'https://cryptomus.com/pay/123'
            }
        }
        
        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_post.return_value.__aenter__.return_value.json.return_value = mock_response
            mock_post.return_value.__aenter__.return_value.status = 200
            
            # Act
            result = await cryptomus_gateway.create_invoice(
                amount=payment_data['amount'],
                currency=payment_data['currency'],
                order_id=payment_data['order_id'],
                description='',
                user_id=0
            )
            
            # Assert
            assert isinstance(result, dict)
            assert result['invoice_id'] == 'crypto_payment_123'
            assert result['payment_url'] == 'https://cryptomus.com/pay/123'


class TestHeleketGateway:
    """Test cases for HeleketGateway."""
    
    @pytest.fixture
    def heleket_gateway(self):
        """Create HeleketGateway instance."""
        return HeleketGateway(
            api_key='test_api_key',
            shop_id='test_shop'
        )
    
    @pytest.mark.asyncio
    async def test_create_payment_success(self, heleket_gateway):
        """Test successful payment creation with Heleket."""
        # Arrange
        payment_data = {
            'amount': 5.00,
            'currency': 'USD',
            'order_id': 'order_123'
        }
        
        mock_response = {
            'success': True,
            'data': {
                'payment_id': 'heleket_payment_123',
                'payment_url': 'https://heleket.io/pay/123'
            }
        }
        
        with patch('aiohttp.ClientSession.post') as mock_post:
            # Heleket create_invoice parses raw text via json.loads
            mock_post.return_value.__aenter__.return_value.text.return_value = '{"invoice_id": "heleket_payment_123", "payment_url": "https://heleket.io/pay/123"}'
            mock_post.return_value.__aenter__.return_value.status = 200
            
            # Act
            result = await heleket_gateway.create_invoice(
                amount=payment_data['amount'],
                currency=payment_data['currency'],
                order_id=payment_data['order_id'],
                description='',
                user_id=0
            )
            
            # Assert
            assert isinstance(result, dict)
            assert result['invoice_id'] == 'heleket_payment_123'
            assert result['payment_url'] == 'https://heleket.io/pay/123'


if __name__ == '__main__':
    pytest.main([__file__])
