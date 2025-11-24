# Payment API Documentation

This document describes the payment gateway integrations and API usage for the engagement bot.

## Overview

The bot supports two payment gateways:
- **Cryptomus**: Cryptocurrency payment processor
- **Helket**: Multi-currency payment processor

## Payment Flow

### 1. Payment Creation
```python
payment_data = {
    'user_id': 123456789,
    'chat_id': -1001234567890,
    'amount': 5.00,
    'gateway': 'cryptomus',  # or 'helket'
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

## Cryptomus Integration

### Configuration
```python
cryptomus = CryptomusGateway(
    api_key='your_api_key',
    merchant_id='your_merchant_id'
)
```

### API Endpoints
- **Create Payment**: `POST /v1/payment`
- **Check Status**: `GET /v1/payment/info`
- **Webhook**: `POST /webhook/cryptomus`

### Payment Data Format
```json
{
    "amount": "5.00",
    "currency": "USD",
    "order_id": "order_123456",
    "url_return": "https://your-bot.com/return",
    "url_callback": "https://your-bot.com/webhook/cryptomus"
}
```

### Response Format
```json
{
    "state": 0,
    "result": {
        "uuid": "payment_uuid",
        "url": "https://cryptomus.com/pay/uuid"
    }
}
```

## Helket Integration

### Configuration
```python
helket = HelketGateway(
    api_key='your_api_key',
    shop_id='your_shop_id'
)
```

### API Endpoints
- **Create Payment**: `POST /api/v1/payments`
- **Check Status**: `GET /api/v1/payments/{id}`
- **Webhook**: `POST /webhook/helket`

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

### Helket Status Codes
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

### Cryptomus Webhook
```python
@app.route('/webhook/cryptomus', methods=['POST'])
async def cryptomus_webhook():
    data = request.get_json()
    
    # Verify signature
    if not verify_cryptomus_signature(data):
        return {'error': 'Invalid signature'}, 400
    
    # Process payment update
    await process_payment_update(data)
    return {'status': 'ok'}
```

### Helket Webhook
```python
@app.route('/webhook/helket', methods=['POST'])
async def helket_webhook():
    data = request.get_json()
    
    # Verify signature
    if not verify_helket_signature(data):
        return {'error': 'Invalid signature'}, 400
    
    # Process payment update
    await process_payment_update(data)
    return {'status': 'ok'}
```

## Security Considerations

### Signature Verification
Always verify webhook signatures to ensure authenticity:

```python
def verify_cryptomus_signature(data):
    expected_signature = hmac.new(
        api_key.encode(),
        json.dumps(data, sort_keys=True).encode(),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(
        expected_signature,
        data.get('signature', '')
    )
```

### API Key Management
- Store API keys in environment variables
- Use different keys for development and production
- Rotate keys regularly
- Monitor for unauthorized usage

## Rate Limiting

### Cryptomus Limits
- 100 requests per minute per API key
- 1000 requests per hour per merchant

### Helket Limits
- 60 requests per minute per API key
- 3600 requests per hour per shop

## Testing

### Test Mode Configuration
```python
# Cryptomus test mode
cryptomus = CryptomusGateway(
    api_key='test_api_key',
    merchant_id='test_merchant',
    test_mode=True
)

# Helket test mode
helket = HelketGateway(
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