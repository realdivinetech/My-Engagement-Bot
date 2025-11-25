# Admin Guide - Engagement Bot

Complete guide for administrators managing the engagement bot.

## Table of Contents
1. [Getting Started](#getting-started)
2. [Group Setup](#group-setup)
3. [Topic Management](#topic-management)
4. [Session Management](#session-management)
5. [Payment Configuration](#payment-configuration)
6. [Ban Management](#ban-management)
7. [User Management](#user-management)
8. [Monitoring & Analytics](#monitoring--analytics)
9. [Troubleshooting](#troubleshooting)

## Getting Started

### Admin Requirements
- Administrator or Creator role in the Telegram group
- Basic understanding of engagement mechanics
- Access to payment gateway credentials (if using paid features)

### Initial Setup
1. Add the bot to your group
2. Grant administrator permissions to the bot
3. Use `/admin` to access the admin panel
4. Configure basic group settings

## Group Setup

### Basic Configuration
```
/admin                    # Access admin panel
/setfine 5.00            # Set ban appeal fine ($5.00)
/setdroppayment 6.00     # Set paid drop price ($6.00)
```

### Group Modes
The bot supports different operational modes:

#### Session Mode (Default)
- Admins manually start/end sessions
- Users drop links during active sessions
- Signout required in designated topic
- Traditional engagement tracking

#### Reaction Mode (20/30 Links)
- Users must react to 20 or 30 posts before dropping
- Automatic reaction counting
- No manual session management
- Continuous engagement

#### Paid Mode
- Users pay for drop permission
- One-time payment per session
- Automatic permission management
- Revenue generation

### Switching Modes
Use the admin panel buttons or commands:
```
/settopicmode <topic_id> session    # Set topic to session mode
/settopicmode <topic_id> links      # Set topic to links mode
/setlinkscount <topic_id> <count>   # Set reaction requirement (5-100)
/setsignout <topic_id>              # Set signout topic
/removetopicmode <topic_id>         # Remove topic configuration
```

## Topic Management

### Understanding Topics
Topics are separate discussion threads within your group. Each topic can have its own:
- Engagement mode
- Rules and settings
- Signout configuration (for session mode)
- User tracking

### Topic Commands
```
/topics                           # View all topics
/settopicmode <topic_id> <mode>   # Set topic mode
/setlinkscount <topic_id> <count> # Set reaction requirement (links mode)
/setsignout <topic_id> <signout_topic_id>  # Set signout topic
/removetopicmode <topic_id>       # Remove topic configuration
```

### Topic Setup Process
1. Create topics in your Telegram group
2. Note the topic IDs (visible in topic URLs)
3. Configure each topic with `/settopicmode`
4. For session topics, set signout topic with `/setsignout`
5. Approve topics for bot operation

### Example Topic Configuration
```
# Main engagement topic (session mode)
/settopicmode 12345 session
/setsignout 12345 67890

# Quick engagement topic (20 reactions)
/settopicmode 11111 20links

# Premium topic (paid drops)
/settopicmode 22222 paid
```

## Session Management

### Session Mode Operations
```
/startsession            # Start new session
/endsession              # End current session
/defaulters              # View users who didn't sign out
/sessionstats            # View session statistics
```

### Session Workflow
1. **Start Session**: Use `/startsession` in main topic
2. **Monitor Drops**: Users drop X/Twitter links
3. **Track Engagement**: Monitor user participation
4. **End Session**: Use `/endsession` when complete
5. **Check Defaulters**: Use `/defaulters` to see who didn't sign out
6. **Review Stats**: Use `/sessionstats` for analytics

### Best Practices
- Announce sessions in advance
- Set clear time limits
- Monitor for spam or fake engagement
- Follow up with defaulters
- Review session performance

## Payment Configuration

### Gateway Setup

#### Cryptomus Configuration
1. Create Cryptomus merchant account
2. Get API key and merchant ID
3. Configure webhook URL: `https://yourbot.com/webhook/cryptomus`
4. Set environment variables:
   ```
   CRYPTOMUS_API_KEY=your_api_key
   CRYPTOMUS_MERCHANT_ID=your_merchant_id
   ```

#### Helket Configuration
1. Create Helket shop account
2. Get API key and shop ID
3. Configure webhook URL: `https://yourbot.com/webhook/helket`
4. Set environment variables:
   ```
   HELKET_API_KEY=your_api_key
   HELKET_SHOP_ID=your_shop_id
   ```

### Payment Settings
```
/paymentsettings         # Access payment configuration
/setfine 5.00           # Set ban appeal fine
/setdroppayment 6.00    # Set paid drop price
/pendingpayments        # View pending payments
```

### Payment Monitoring
- Monitor payment success rates
- Track revenue by payment method
- Review failed payments
- Handle customer support issues

## Ban Management

### Ban Commands
```
/ban @username reason [days]      # Ban user (temp or permanent)
/unban @username                  # Unban user
```

### Ban Types

#### Permanent Ban
```
/ban @spammer fake_engagement    # Permanent ban for fake engagement
/ban @violator spam              # Permanent ban for spam
```

#### Temporary Ban
```
/ban @user late_signout 24       # 24-hour ban for late signout
/ban @user minor_violation 6     # 6-hour ban for minor violation
```

### Ban Appeal Process
1. User receives ban notification with fine amount
2. User chooses payment method (Cryptomus/Helket)
3. User completes payment
4. Bot automatically lifts ban and sends invite link
5. Admin receives notification of paid appeal

### Ban Management Best Practices
- Document ban reasons clearly
- Use temporary bans for minor violations
- Set reasonable fine amounts
- Monitor appeal success rates
- Review ban patterns for policy improvements

## User Management

### User Commands
```
/userinfo @username      # View user information
/userstats @username     # View user statistics
/resetuser @username     # Reset user reputation
/warnuser @username      # Issue warning to user
```

### Reputation System
Users earn/lose points for:
- **+10 points**: Accepted drop
- **+5 points**: Quality engagement
- **+3 points**: Session completion
- **-15 points**: Fake engagement
- **-10 points**: Spam behavior
- **-5 points**: Late signout

### User Monitoring
- Track user engagement quality
- Monitor for suspicious patterns
- Review reputation trends
- Identify top contributors

## Monitoring & Analytics

### Analytics Commands
```
/stats                   # Group statistics
/leaderboard            # Top users
/analytics              # Detailed analytics
/export                 # Export data
```

### Key Metrics
- **Engagement Rate**: Percentage of users who complete sessions
- **Drop Quality**: Average engagement per drop
- **Retention Rate**: Users returning for multiple sessions
- **Revenue**: Payment processing statistics
- **Violation Rate**: Percentage of problematic users

### Regular Monitoring Tasks
- Daily: Check active sessions and user activity
- Weekly: Review analytics and user feedback
- Monthly: Analyze trends and adjust settings
- Quarterly: Review payment gateway performance

## Troubleshooting

### Common Issues

#### Bot Not Responding
1. Check bot permissions
2. Verify bot is added to group
3. Ensure admin privileges are granted
4. Check for API rate limits

#### Payment Issues
1. Verify gateway configuration
2. Check webhook URLs
3. Review API key validity
4. Monitor payment gateway status

#### Session Problems
1. Ensure proper topic configuration
2. Check signout topic settings
3. Verify user permissions
4. Review session timing

#### Topic Configuration Issues
1. Verify topic IDs are correct
2. Check topic approval status
3. Ensure proper mode settings
4. Review signout configurations

### Debug Commands
```
/debug status           # Bot status information
/debug payments         # Payment system status
/debug topics           # Topic configuration status
/debug sessions         # Active session information
```

### Getting Help
1. Check bot logs for error messages
2. Review this admin guide
3. Test with a small group first
4. Contact technical support if needed

### Best Practices Summary
- Start with simple configurations
- Monitor user feedback regularly
- Adjust settings based on group behavior
- Keep payment settings reasonable
- Document your group's specific rules
- Train other admins on bot usage
- Regular backup of important data
- Stay updated with bot improvements

## Advanced Features

### Custom Commands
Configure custom responses and automation rules through the admin panel.

### Integration Options
- Export data to external analytics tools
- Connect with other bots for enhanced functionality
- API access for custom integrations

### Scaling Considerations
- Monitor performance with large groups
- Consider multiple topic configurations
- Plan for payment volume increases
- Prepare for user growth

This guide covers the essential aspects of bot administration. For specific technical issues or feature requests, consult the technical documentation or contact support.
### Defaulter Management
```
/warndefaulters                   # Warn all defaulters
/mutedefaulters [days]            # Temporarily restrict defaulters
/bandefaulters [days]             # Ban/kick defaulters (optional temp)
```
### Meta Commands
```
/admincommands                    # List all admin-only commands
/stats                            # Show bot stats for the current group
```
