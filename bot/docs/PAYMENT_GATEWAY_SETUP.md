# Payment Gateway Setup Guide

## Overview

Payments are centrally managed in this bot instance. API credentials are stored securely in the database and used by the payment service. Admins do not configure gateways via commands in this deployment; instead, use the payment operations commands for payouts and user payment monitoring.

## Supported Payment Gateways

1. **Cryptomus** - Cryptocurrency payment processor
2. **Heleket** - Multi-currency payment gateway

## Deployment Notes

### Legacy Approach
- Payment API keys in `.env`
- Shared gateway account per bot instance

### Current Approach
- Credentials stored in the database
- Centralized management by platform owner
- Multi-tenant ready

## Admin Payment Operations

### Commands
```
/balance           # View admin balance
/requestpayout     # Request payout
/checkpayout <id>  # Check payout status
/approvepayout <id> # Approve payout (owner)
```

### User Payment Commands
```
/payfine           # Pay fine to unban
/payunmute         # Pay to unmute
/buydrop           # Purchase drop permission
/checkpayment      # Check payment status
/pendingpayments   # View pending payments
```

## Gateway Configuration (Optional)

In deployments where admin gateway configuration is enabled, credentials are managed via the PaymentConfigManager and related command handlers. If your instance requires gateway setup, contact the platform owner or enable the configuration module.

## Test Mode vs Live Mode

### Test Mode (Recommended for Initial Setup)
- ✅ No real money transactions
- ✅ Safe for testing
- ✅ Verify integration works
- ✅ Test user flow
- ❌ Payments won't actually process

### Live Mode (Production)
- ✅ Real money transactions
- ✅ Actual payment processing
- ⚠️ Requires valid payment gateway account
- ⚠️ Real charges apply

**Best Practice**: Always test in Test Mode first, then switch to Live Mode when everything works correctly.

## Security Considerations

### Credential Storage
- API credentials are stored in the database
- Only accessible by admins
- Not exposed in logs or error messages
- Masked when displayed (only first 8 characters shown)

### Access Control
- Only users with admin privileges can configure gateways
- Admin IDs are defined in `.env` file
- Each configuration action is logged with admin ID

### Best Practices
1. **Use Test Mode First**: Always configure and test in test mode before going live
2. **Rotate Keys Regularly**: Update your API keys periodically
3. **Monitor Transactions**: Regularly check your payment gateway dashboard
4. **Limit Admin Access**: Only give admin privileges to trusted users
5. **Keep Backups**: Backup your database regularly

## Troubleshooting

### Gateway Not Working

1. **Check Gateway Status**:
   ```
   /viewgateways
   ```
   Ensure the gateway is enabled.

2. **Verify Credentials**:
   - Log in to your payment gateway dashboard
   - Verify API key and merchant/shop ID are correct
   - Check if API access is enabled

3. **Check Mode**:
   - Ensure you're in the correct mode (Test/Live)
   - Test mode won't process real payments

### Payment Creation Fails

1. **Check Available Gateways**:
   ```
   /viewgateways
   ```
   At least one gateway must be configured and enabled.

2. **Verify API Limits**:
   - Check your payment gateway account for rate limits
   - Ensure your account is active and in good standing

3. **Review Logs**:
   - Check bot logs for detailed error messages
   - Look for API response errors

### Cannot Configure Gateway

1. **Verify Admin Status**:
   - Ensure your Telegram user ID is in the `ADMIN_IDS` list in `.env`
   - Restart the bot after adding your ID

2. **Database Issues**:
   - Ensure database file has write permissions
   - Check database file path is correct

## Migration from Old System

If you're upgrading from the old environment variable system:

1. **Keep Bot Token and Admin IDs in `.env`**:
   ```env
   BOT_TOKEN=your_bot_token
   ADMIN_IDS=123456789,987654321
   DATABASE_PATH=./data/bot.db
   ```

2. **Remove Payment Gateway Variables**:
   - Delete `CRYPTOMUS_API_KEY`, `CRYPTOMUS_MERCHANT_ID`
   - Delete `HELKET_API_KEY`, `HELKET_SHOP_ID`
   - These are no longer used

3. **Configure Through Bot**:
   - Start the bot
   - Use `/setupgateway` to configure your payment gateways
   - Test the new configuration

4. **Update Documentation**:
   - Inform other admins about the new system
   - Share this guide with them

## Multi-Tenant Deployment

This new system makes the bot ready for multi-tenant SaaS deployment:

1. **Each Admin Has Own Gateway**:
   - Different bot instances can use different payment accounts
   - No credential sharing between admins

2. **Easy Onboarding**:
   - New admins can configure their own gateways
   - No need for server access or code changes

3. **Scalability**:
   - Add unlimited payment gateway configurations
   - Support for future gateway integrations

## Future Enhancements

Planned features for payment gateway management:

- [ ] Support for additional payment gateways (Stripe, PayPal, etc.)
- [ ] Payment analytics and reporting
- [ ] Automated gateway health checks
- [ ] Multi-currency support
- [ ] Webhook configuration through bot
- [ ] Payment gateway failover/fallback

## Support

If you encounter issues with payment gateway configuration:

1. Check this documentation first
2. Review bot logs for error messages
3. Verify your payment gateway account status
4. Contact your payment gateway support if API issues persist

## Example Workflow

Here's a complete example of setting up and using a payment gateway:

```bash
# 1. Admin starts gateway setup
/setupgateway

# 2. Bot presents gateway options
# Admin selects "💎 Cryptomus"

# 3. Admin enters API credentials
# API Key: abc123def456...
# Merchant ID: merchant_789...

# 4. Admin selects Test Mode

# 5. Bot confirms configuration
✅ Cryptomus configured successfully!
Mode: Test Mode
Status: Enabled

# 6. Admin views configured gateways
/viewgateways

# 7. User makes a payment
/buydrop

# 8. Bot creates invoice using Cryptomus
# User completes payment

# 9. Admin switches to Live Mode when ready
/togglegateway cryptomus
```

## Conclusion

The new admin-configurable payment gateway system provides:

- ✅ Better security (no credentials in code)
- ✅ Easier management (configure through bot)
- ✅ Multi-tenant ready (each admin has own gateway)
- ✅ Flexible deployment (no server access needed)
- ✅ Better scalability (support multiple gateways)

This makes the bot production-ready and suitable for SaaS deployment where multiple admins can manage their own payment processing independently.

# Payment Gateway Configuration Changes

## 🎉 Major Update: Admin-Configurable Payment Gateways

The Engagement Bot has been upgraded with a new payment gateway configuration system that allows admins to configure payment gateways directly through bot commands instead of environment variables.

## What Changed?

### Before ❌
```env
# .env file
CRYPTOMUS_API_KEY=your_key_here
CRYPTOMUS_MERCHANT_ID=your_merchant_id
HELKET_API_KEY=your_key_here
HELKET_SHOP_ID=your_shop_id
```

- Payment credentials hardcoded in `.env` file
- Required server access to change
- All admins shared same payment account
- Difficult for multi-tenant deployment

### After ✅
```bash
# Configure through bot commands
/setupgateway
/viewgateways
/togglegateway <name>
/deletegateway <name>
```

- Configure payment gateways through bot
- No server access needed
- Each admin can use their own payment account
- Ready for multi-tenant SaaS deployment

## New Features

### 1. Interactive Gateway Setup
```
/setupgateway
```
- Step-by-step guided setup
- Choose between Cryptomus or Helket
- Enter API credentials securely
- Select Test or Live mode
- Instant activation

### 2. Gateway Management
```
/viewgateways          # View all configured gateways
/togglegateway <name>  # Enable/disable a gateway
/deletegateway <name>  # Remove gateway configuration
```

### 3. Secure Storage
- Credentials stored in database (not code)
- Only accessible by admins
- Masked when displayed
- Audit trail of configuration changes

### 4. Test Mode Support
- Test payments without real transactions
- Switch between Test and Live modes easily
- Verify integration before going live

## Quick Start Guide

### For New Installations

1. **Set up bot basics** (`.env` file):
   ```env
   BOT_TOKEN=your_telegram_bot_token
   ADMIN_IDS=123456789,987654321
   DATABASE_PATH=./data/bot.db
   ```

2. **Start the bot**:
   ```bash
   python main.py
   ```

3. **Configure payment gateway** (in Telegram):
   ```
   /setupgateway
   ```
   Follow the interactive prompts to configure Cryptomus or Helket.

4. **Verify configuration**:
   ```
   /viewgateways
   ```

### For Existing Installations (Migration)

1. **Update your code**:
   ```bash
   git pull origin main
   pip install -r requirements.txt
   ```

2. **Update `.env` file**:
   - Keep `BOT_TOKEN` and `ADMIN_IDS`
   - Remove old payment gateway variables:
     - `CRYPTOMUS_API_KEY`
     - `CRYPTOMUS_MERCHANT_ID`
     - `HELKET_API_KEY`
     - `HELKET_SHOP_ID`

3. **Restart the bot**:
   ```bash
   python main.py
   ```

4. **Configure gateways through bot**:
   ```
   /setupgateway
   ```

## New Admin Commands

| Command | Description |
|---------|-------------|
| `/setupgateway` | Start interactive gateway configuration |
| `/viewgateways` | View all configured payment gateways |
| `/togglegateway <name>` | Enable or disable a gateway |
| `/deletegateway <name>` | Remove gateway configuration |

## Architecture Changes

### New Files Added

1. **`bot/database/payment_config.py`**
   - Payment configuration database manager
   - CRUD operations for gateway configs
   - Secure credential storage

2. **`bot/handlers/payment_config_handlers.py`**
   - Interactive gateway setup handlers
   - Conversation flow management
   - Gateway management commands

3. **`bot/docs/PAYMENT_GATEWAY_SETUP.md`**
   - Comprehensive setup guide
   - Troubleshooting tips
   - Security best practices

### Modified Files

1. **`main.py`**
   - Added payment config handlers
   - Integrated conversation handler
   - Database initialization for payment configs

2. **`bot/payments/payment_service.py`**
   - Now loads credentials from database
   - Dynamic gateway initialization
   - Better error handling

3. **`config.py`**
   - Removed hardcoded payment gateway configs
   - Added documentation comments
   - Backward compatibility notes

4. **`.env.example`**
   - Removed payment gateway variables
   - Added migration instructions
   - Updated documentation

## Database Schema

New table added:

```sql
CREATE TABLE payment_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gateway_name TEXT NOT NULL UNIQUE,
    api_key TEXT,
    merchant_id TEXT,
    shop_id TEXT,
    test_mode INTEGER DEFAULT 1,
    enabled INTEGER DEFAULT 0,
    configured_by INTEGER,
    configured_at TEXT,
    last_updated TEXT,
    metadata TEXT
);
```

## Benefits

### For Admins
- ✅ Easy configuration through bot commands
- ✅ No server access required
- ✅ Test mode for safe testing
- ✅ Multiple gateway support
- ✅ Independent payment accounts

### For Developers
- ✅ Cleaner codebase (no hardcoded credentials)
- ✅ Better security (database storage)
- ✅ Easier deployment (no .env changes)
- ✅ Multi-tenant ready
- ✅ Scalable architecture

### For Users
- ✅ More reliable payment processing
- ✅ Multiple payment options
- ✅ Better uptime (fallback gateways)
- ✅ Faster issue resolution

## Security Improvements

1. **No Credentials in Code**: API keys never stored in code or config files
2. **Database Encryption**: Credentials stored in database (can be encrypted)
3. **Access Control**: Only admins can configure gateways
4. **Audit Trail**: All configuration changes logged with admin ID
5. **Masked Display**: Credentials masked when displayed (only first 8 chars)

## Multi-Tenant Ready

This update makes the bot ready for SaaS deployment:

- Each admin can configure their own payment gateway
- No credential sharing between bot instances
- Easy onboarding for new admins
- Scalable to unlimited instances

## Backward Compatibility

The bot maintains backward compatibility:

- Old environment variables are ignored (not used)
- Existing payment flows work the same
- Database migrations handled automatically
- No breaking changes for users

## Testing

To test the new system:

1. **Configure in Test Mode**:
   ```
   /setupgateway
   ```
   Select Test Mode during setup

2. **Create Test Payment**:
   ```
   /buydrop
   ```

3. **Verify Payment Flow**:
   - Check payment URL is generated
   - Test payment completion
   - Verify status updates

4. **Switch to Live Mode**:
   ```
   /togglegateway cryptomus
   ```
   (Configure with live credentials first)

## Troubleshooting

### Common Issues

**Issue**: "No payment gateways configured"
**Solution**: Run `/setupgateway` to configure a gateway

**Issue**: "Gateway not available"
**Solution**: Run `/viewgateways` and ensure gateway is enabled

**Issue**: "Invalid credentials"
**Solution**: Verify API key and merchant/shop ID in your payment gateway dashboard

**Issue**: "Cannot configure gateway"
**Solution**: Ensure your Telegram user ID is in `ADMIN_IDS` in `.env`

## Documentation

Full documentation available at:
- **Setup Guide**: `bot/docs/PAYMENT_GATEWAY_SETUP.md`
- **API Documentation**: `bot/docs/API.md`
- **Admin Guide**: `bot/docs/ADMIN_GUIDE.md`

## Support

For issues or questions:
1. Check documentation first
2. Review bot logs for errors
3. Verify payment gateway account status
4. Open an issue on GitHub

## Future Enhancements

Planned features:
- [ ] Additional payment gateways (Stripe, PayPal)
- [ ] Payment analytics dashboard
- [ ] Automated gateway health checks
- [ ] Webhook configuration through bot
- [ ] Multi-currency support
- [ ] Gateway failover/fallback

## Conclusion

This update significantly improves the bot's payment system by:

1. Making it easier for admins to configure payment gateways
2. Improving security by removing credentials from code
3. Enabling multi-tenant deployment
4. Providing better flexibility and scalability

The bot is now production-ready and suitable for SaaS deployment where multiple admins can independently manage their payment processing.

---

**Version**: 2.0.0
**Date**: 2024-11-24
**Breaking Changes**: None (backward compatible)
**Migration Required**: Yes (simple - just reconfigure through bot)
