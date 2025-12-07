# Payment API Documentation

This document describes the payment gateway integrations and API usage for the engagement bot.

## Overview

The bot supports one payment gateway:
- **Heleket**: Multi-currency payment processor

## Payment Flow

### 1. Payment Creation
```python
payment_data = {
    'user_id': 123456789,
    'chat_id': -1001234567890,
    'amount': 5.00,
    'gateway': 'heleket',
    'purpose': 'fine',       # or 'drop_permission'
    'reference_id': ban_id   # optional reference
}

result = await payment_service.create_payment(payment_data)
```

### 2. Payment Status Check
```python
status = await payment_service.check_payment_status(payment_id)
```

### 3. Payment Completion
Payments are automatically processed via webhooks or periodic status checks.

## Heleket Integration

## Heleket Integration

### Configuration
```python
heleket = HeleketGateway(
    api_key='your_api_key',
    shop_id='your_shop_id'
)
```

### API Endpoints
- **Create Payment**: `POST /api/v1/payments`
- **Check Status**: `GET /api/v1/payments/{id}`
- **Webhook**: `POST /webhook/heleket`

### Payment Data Format
```json
{
    "amount": 5.00,
    "currency": "USD",
    "order_id": "order_123456",
    "description": "Ban appeal payment",
    "return_url": "https://your-bot.com/return",
    "webhook_url": "https://your-bot.com/webhook/helket"
}
```

### Response Format
```json
{
    "success": true,
    "data": {
        "payment_id": "helket_payment_id",
        "payment_url": "https://helket.io/pay/id"
    }
}
```

## Payment Status Codes

### Cryptomus Status Codes
- `0`: Success
- `1`: Pending
- `2`: Failed
- `3`: Cancelled
- `4`: Expired

### Heleket Status Codes
- `pending`: Payment created, waiting for payment
- `processing`: Payment being processed
- `completed`: Payment successful
- `failed`: Payment failed
- `cancelled`: Payment cancelled
- `expired`: Payment expired

## Error Handling

### Common Errors
```python
{
    'success': False,
    'error': 'Invalid gateway',
    'code': 'INVALID_GATEWAY'
}
```

### Error Codes
- `INVALID_GATEWAY`: Unsupported payment gateway
- `INVALID_AMOUNT`: Amount is invalid or too low
- `PAYMENT_NOT_FOUND`: Payment ID not found
- `GATEWAY_ERROR`: Error from payment gateway
- `NETWORK_ERROR`: Network connection error

## Webhook Handling

### Heleket Webhook
```python
@app.route('/webhook/heleket', methods=['POST'])
async def heleket_webhook():
    data = request.get_json()
    
    # Verify signature
    if not verify_heleket_signature(data):
        return {'error': 'Invalid signature'}, 400
    
    # Process payment update
    await process_payment_update(data)
    return {'status': 'ok'}
```

## Security Considerations

### Signature Verification
Always verify webhook signatures to ensure authenticity.

### API Key Management
- Store API keys in environment variables
- Use different keys for development and production
- Rotate keys regularly
- Monitor for unauthorized usage

## Rate Limiting

### Heleket Limits
- 60 requests per minute per API key
- 3600 requests per hour per shop

## Testing

### Test Mode Configuration
```python
# Heleket test mode
heleket = HeleketGateway(
    api_key='test_api_key',
    shop_id='test_shop',
    test_mode=True
)
```

### Test Payment Data
Use test amounts and currencies for development:
- Test amounts: 0.01, 1.00, 5.00
- Test currencies: USD, EUR, BTC
- Test cards/wallets provided by payment processors

## Monitoring and Logging

### Payment Logging
```python
logger.info(f"Payment created: {payment_id} for user {user_id}")
logger.info(f"Payment completed: {payment_id} amount ${amount}")
logger.error(f"Payment failed: {payment_id} error: {error}")
```

### Metrics to Track
- Payment success rate
- Average payment time
- Gateway response times
- Error rates by gateway
- Revenue by payment method

## Support and Troubleshooting

### Common Issues
1. **Payment stuck in pending**: Check gateway status, verify webhooks
2. **Webhook not received**: Verify URL, check firewall settings
3. **Signature verification fails**: Check API key, verify payload format
4. **Gateway timeout**: Implement retry logic, check network connectivity

### Debug Mode
Enable debug logging for payment operations:
```python
logging.getLogger('bot.payments').setLevel(logging.DEBUG)
```

This will log all payment API requests and responses for troubleshooting.
