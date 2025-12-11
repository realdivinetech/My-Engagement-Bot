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

#### Links Mode (links:N)
- Admins set reaction requirement N (e.g., `links:20`)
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
/settopicmode <topic_id> session     # Set topic to session mode
/settopicmode <topic_id> links:<N>   # Set topic to links mode (N reactions)
/setlinkscount <topic_id> <count>    # Set reaction requirement (5-100)
/setsignout <topic_id>               # Set signout topic
/removetopicmode <topic_id>          # Remove topic configuration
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
6. Ask users to start the bot in DM; first‑time drops require DM availability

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

## Payments

### Admin Payment Operations
```
/adminbalance            # View admin/group balances (DM)
/requestpayout           # Request payout
/checkpayout <id>        # Check payout status
/approvepayout <id>      # Approve payout (owner)
```

Notes:
- Finance admin per group controls payout eligibility; default is auto‑set to the group owner on approval
- Group selection comes first for payout/balance flows; only the finance admin sees payout options

 ### User Payment Commands
 ```
 /pay                     # Open payment menu in DM
 /payfine                 # Pay fine to unban
 /payunmute               # Pay to unmute
 /buydrop                 # Purchase drop permission
 /checkpayment            # Check payment status
 /pendingpayments         # View pending payments
 ```

 ### Payment Monitoring
  - Monitor payment success rates
  - Track revenue by payment method
  - Review failed payments
  - Handle customer support issues

### Group Subscriptions (Multi‑Tenant)
- Each group has its own subscription; unpaid groups are inactive for non‑admins.
- The 7‑day trial starts when the bot is added and made admin in the group.
- Admin messages bypass inactivity gating; normal users require active subscription, trial, or free mode.
- To subscribe: users open `/pay` in DM → choose `🪪 Subscribe Group` → select the target group → pay via Heleket.
- Subscription fee is configurable via `SUBSCRIPTION_FEE_USD`.
- Superadmins can enable free mode per group with `/setfreegroup <chat_id> <on|off>`.

### Custom Bot (Premium)
- Users request a premium single‑group bot using `/custombot` in DM.
- Intake collects bot name and superadmin IDs; payment of a configurable fee (default $20) is required.
- After payment, you receive a notification with request details (requires `CREATOR_ID`).
- Custom bots are limited to one group; subscription for that group is separate and starts with a 7‑day trial upon approval.

## Ban Management

### Ban Commands
```
/ban @username reason [days]      # Ban user (temp or permanent)
/unban @username                  # Unban user
/mute @username [days]            # Temporarily restrict user
/unmute @username                 # Remove mute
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
 2. User chooses payment method (Heleket)
 3. User completes payment
 4. Bot automatically lifts ban and sends invite link
 5. Admin receives notification of paid appeal

### Ban Management Best Practices
- Document ban reasons clearly
- Use temporary bans for minor violations
- Set reasonable fine amounts
- Monitor appeal success rates
- Review ban patterns for policy improvements

## Reputation & Users

### Admin Reputation Tools
```
/userpoint <tg_id>       # View a user’s points
/addpoints <tg_id> <Δ>   # Adjust a user’s points
/warn <@username>        # Add warning (auto-ban at 3)
/removewarn <@username>  # Remove a warning
```

### Reputation Guidelines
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

## Monitoring & Tools

### Commands
```
/stats                   # Group statistics
/leaderboard             # Top users
/export                  # Export session data
/scam                    # Review last session scam attempts
/admincommands           # List admin-only commands
/adminmanual             # Admin manual (also available to group registrars in DM)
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
1. Use `/pendingpayments` in DM to review pending items
2. Ask users to send `/checkpayment <invoice>` for status
3. If confirmations are delayed, verify webhook availability or rely on bot polling
4. For gateway problems, contact platform support — gateway setup is centralized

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
