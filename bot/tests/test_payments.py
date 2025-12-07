"""
Tests for payment functionality.
"""

import pytest
from unittest.mock import AsyncMock, patch
from bot.payments.payment_service import PaymentService
from bot.payments.heleket import HeleketGateway

# Suppress noisy RuntimeWarning from AsyncMock in this module
pytestmark = pytest.mark.filterwarnings(
    "ignore:coroutine .* never awaited:RuntimeWarning"
)


class TestPaymentService:
    """Test cases for PaymentService."""

    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock()

    @pytest.fixture
    def mock_heleket(self):
        """Create mock Heleket gateway."""
        return AsyncMock(spec=HeleketGateway)

    @pytest.fixture
    def payment_service(self, mock_db_manager):
        """Create PaymentService instance with mock dependencies."""
        return PaymentService(mock_db_manager)

    @pytest.mark.asyncio
    async def test_create_payment_success(
        self, payment_service, mock_db_manager, mock_heleket
    ):
        """Test successful payment creation."""
        # Arrange
        user_id = 123456789
        chat_id = -1001234567890
        amount = 5.00
        gateway = "heleket"
        purpose = "fine"

        with patch.object(
            payment_service,
            "get_available_gateways",
            new=AsyncMock(return_value=["heleket"]),
        ):
            with patch.object(
                payment_service,
                "_get_gateway",
                new=AsyncMock(return_value=mock_heleket),
            ):
                mock_heleket.create_invoice.return_value = {
                    "invoice_id": "heleket_123",
                    "payment_url": "https://heleket.io/pay/123",
                    "status": "pending",
                }
                mock_db_manager.create_payment.return_value = "payment_123"

                # Act
                result = await payment_service.create_payment(
                    user_id, amount, gateway, purpose, chat_id
                )

                # Assert
                assert result["success"] is True
                assert result["payment_id"] == "payment_123"
                assert result["invoice_id"] == "heleket_123"
                assert result["payment_url"] == "https://heleket.io/pay/123"
                mock_heleket.create_invoice.assert_called_once()
                mock_db_manager.create_payment.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_payment_invalid_gateway(
        self, payment_service, mock_db_manager
    ):
        """Test payment creation with invalid gateway."""
        # Arrange
        user_id = 123456789
        chat_id = -1001234567890
        amount = 5.00
        gateway = "invalid_gateway"
        purpose = "fine"

        # Act
        with patch.object(
            payment_service,
            "get_available_gateways",
            new=AsyncMock(return_value=["heleket"]),
        ):
            result = await payment_service.create_payment(
                user_id, amount, gateway, purpose, chat_id
            )

        # Assert
        assert result["success"] is False
        assert "error" in result
        mock_db_manager.create_payment.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_payment_status_completed(
        self, payment_service, mock_db_manager, mock_heleket
    ):
        """Test checking payment status - completed."""
        # Arrange
        payment_id = "payment_123"

        mock_payment_data = {
            "payment_id": payment_id,
            "gateway": "heleket",
            "gateway_payment_id": "heleket_123",
            "status": "pending",
        }

        mock_db_manager.get_payment_by_identifier.return_value = mock_payment_data

        with patch.object(
            payment_service, "_get_gateway", new=AsyncMock(return_value=mock_heleket)
        ):
            mock_heleket.check_payment_status.return_value = "completed"
            mock_db_manager.update_payment_status.return_value = True

            # Act
            result = await payment_service.check_payment_status(payment_id)

            # Assert
            assert result["status"] == "completed"
            assert mock_db_manager.update_payment_status.call_count >= 1

    @pytest.mark.asyncio
    async def test_check_payment_status_not_found(
        self, payment_service, mock_db_manager
    ):
        """Test checking payment status - payment not found."""
        # Arrange
        payment_id = "nonexistent_payment"
        mock_db_manager.get_payment_by_identifier.return_value = None

        # Act
        result = await payment_service.check_payment_status(payment_id)

        # Assert
        assert result["status"] in ["pending", "not_found"]


    @pytest.mark.asyncio
    async def test_create_payment_gateway_not_configured(self, payment_service):
        """Fails when no gateways are available."""
        user_id = 123
        chat_id = -1001
        amount = 10.0
        purpose = "drop_permission"
        with patch.object(
            payment_service, "get_available_gateways", new=AsyncMock(return_value=[])
        ):
            res = await payment_service.create_payment(user_id, amount, "heleket", purpose, chat_id)
            assert res["success"] is False
            assert "No payment gateway configured" in res.get("error", "")

    @pytest.mark.asyncio
    async def test_process_completion_group_subscription(self, payment_service, mock_db_manager):
        """Activates group subscription on completed payment."""
        invoice_id = "INV-123"
        mock_db_manager.update_payment_status.return_value = True
        mock_db_manager.get_payment_by_identifier.return_value = {
            "id": 1,
            "invoice_id": invoice_id,
            "user_id": 42,
            "chat_id": -10099,
            "amount": 10.0,
            "purpose": "group_subscription",
            "gateway": "heleket",
        }
        payment_service.db = mock_db_manager
        await payment_service.process_payment_completion(invoice_id)
        mock_db_manager.activate_group_subscription.assert_called_once_with(-10099, months=1)

    @pytest.mark.asyncio
    async def test_process_completion_custombot_fee(self, payment_service, mock_db_manager):
        """Marks latest custom bot request paid."""
        invoice_id = "INV-456"
        mock_db_manager.update_payment_status.return_value = True
        mock_db_manager.get_payment_by_identifier.return_value = {
            "id": 2,
            "invoice_id": invoice_id,
            "user_id": 55,
            "chat_id": None,
            "amount": 20.0,
            "purpose": "custom_bot_fee",
            "gateway": "heleket",
        }
        mock_db_manager.get_latest_custom_bot_request.return_value = {"id": 99, "status": "awaiting_payment"}
        payment_service.db = mock_db_manager
        await payment_service.process_payment_completion(invoice_id)
        mock_db_manager.set_custom_bot_request_status.assert_called_once_with(99, "paid")

class TestHeleketGateway:
    """Test cases for HeleketGateway."""

    @pytest.fixture
    def heleket_gateway(self):
        """Create HeleketGateway instance."""
        return HeleketGateway(api_key="test_api_key", shop_id="test_shop")

    @pytest.mark.asyncio
    async def test_create_payment_success(self, heleket_gateway):
        """Test successful payment creation with Heleket."""
        # Arrange
        payment_data = {"amount": 5.00, "currency": "USD", "order_id": "order_123"}

        with patch("aiohttp.ClientSession.post") as mock_post:
            # Heleket create_invoice parses raw text via json.loads
            mock_post.return_value.__aenter__.return_value.text = AsyncMock(
                return_value='{"invoice_id": "heleket_payment_123", "payment_url": "https://heleket.io/pay/123"}'
            )
            mock_post.return_value.__aenter__.return_value.status = 200

            # Act
            result = await heleket_gateway.create_invoice(
                amount=payment_data["amount"],
                currency=payment_data["currency"],
                order_id=payment_data["order_id"],
                description="",
                user_id=0,
            )

            # Assert
            assert isinstance(result, dict)
            assert result["invoice_id"] == "heleket_payment_123"
            assert result["payment_url"] == "https://heleket.io/pay/123"


if __name__ == "__main__":
    pytest.main([__file__])
