# User Guide - Engagement Bot

Complete guide for users participating in engagement sessions.

## Table of Contents
1. [Getting Started](#getting-started)
2. [Understanding Modes](#understanding-modes)
3. [How to Participate](#how-to-participate)
4. [Payment System](#payment-system)
5. [Reputation System](#reputation-system)
6. [Commands Reference](#commands-reference)
7. [Tips for Success](#tips-for-success)
8. [Troubleshooting](#troubleshooting)

## Getting Started

### What is the Engagement Bot?
The engagement bot helps manage X/Twitter engagement sessions in Telegram groups. Users share their content and engage with others' posts to build a supportive community.

### Basic Setup
1. Join the Telegram group
2. Set your Twitter handle: `/xid @yourhandle`
3. Read the group rules: `/rules`
4. Check your stats: `/points`

### First Steps
```
/xid @yourtwitter        # Set your Twitter handle
/commands               # See all available user commands
/manual                  # Read the user manual
/rules                   # Understand the rules
/points                  # Check your current points
```

## Understanding Modes

### Session Mode
**How it works:**
- Admins start and end sessions manually
- Drop your X/Twitter links when session is active
- Engage with others' content (like, retweet, comment)
- Sign out in the designated signout topic when done

**Commands:**
- Just paste your X/Twitter link during active sessions
- Type "Done" in signout topic when finished

### Links Mode (links:N)
**How it works:**
- Admins set a reaction requirement N (e.g., `links:20`)
- Bot automatically tracks reactions
- No manual sessions — continuous engagement
- Quality reactions count more than spam

**Process:**
1. React to others' posts with genuine engagement
2. Build up your reaction count
3. Once you reach the requirement, drop your link
4. Your reaction count resets after successful drop

### Paid Mode
**How it works:**
- Purchase drop permission for each session
 - Choose payment method (Heleket)
 - One payment = one drop permission
 - Automatic permission management

**Process:**
1. Use `/buydrop` to purchase permission
2. Choose payment gateway
3. Complete payment
4. Drop your link once payment is confirmed

## How to Participate

### Dropping Links
**Supported formats:**
- `https://twitter.com/username/status/123456`
- `https://x.com/username/status/123456`
- `twitter.com/username/status/123456`
- `x.com/username/status/123456`

**Before you drop:**
- Start the bot in DM so it can message you
- Ensure the bot can DM you (privacy settings)

**What happens when you drop:**
1. Bot may delete your original message (depending on mode)
2. Bot reposts in structured format:
   ```
   👤 TG: @yourusername
   🐦 X: @yourhandle
   🔗 [Your Link]
   ```

### Engaging with Others
**Quality engagement includes:**
- Genuine likes on posts
- Meaningful retweets
- Thoughtful comments
- Sharing relevant content

**What NOT to do:**
- Spam reactions
- Fake engagement
- Bot-like behavior
- Inappropriate comments
- Use links with tracking parameters (they will be removed)

### Session Participation (Session Mode)
1. **Wait for session start** - Admin announces when sessions begin
2. **Drop your link** - Share your X/Twitter content
3. **Engage actively** - Like, retweet, and comment on others' posts
4. **Sign out properly** - Type "Done" in signout topic
5. **Earn points** - Get reputation points for quality participation

### Anti‑Scam & XID Mapping
**Protections:**
- Drops are deleted if the link’s X ID is mapped to another Telegram account
- Dropping links tied to banned/muted owners is not allowed
- Conflicting usernames/XIDs will reduce reputation

**Fixes:**
- Use `/changexid @handle` to set or change your X handle
- Auto‑approval applies when the handle isn’t mapped to another account
- If the handle is in use, your request enters admin review

## Payment System

### When Payments are Required

#### Ban Appeals
- If you're banned, you can pay a fine to appeal
- Fine amount set by group admins (typically $5-10)
- Automatic unban after successful payment
- New invite link sent via DM

#### Paid Drop Permission
- Some groups require payment for drop access
- One-time payment per session or topic
- Instant permission after payment confirmation

### Payment Process
 1. **Choose Gateway**: Select Heleket
  2. **Create Payment**: Bot generates payment link
  3. **Complete Payment**: Follow payment instructions
  4. **Automatic Processing**: Bot confirms and grants access
  5. **Receive Confirmation**: Get success notification

### Payment Commands
```
/pay                     # Open payment menu in DM
/buydrop                 # Purchase drop permission
/payfine                 # Pay fine to unban (if banned)
/payunmute               # Pay to unmute (if muted)
/checkpayment            # Check payment status
/pendingpayments         # View pending payments
/balance                 # View your wallet; see group balances for groups you manage or registered
```

### Group Subscriptions
- Each group has its own subscription and trial.
- Non‑paid groups are inactive for regular users; admins can still manage.
- The 7‑day trial starts when the bot is added and made admin in the group.
- Subscribe from DM: open `/pay` → tap `🪪 Subscribe Group` → select your group → pay via Heleket.
- Some groups may be put in free mode by superadmins, allowing bot usage without subscription.

### Admin Manual Access (Registrars)
- If you added the bot to a group (registrar), you can access `/adminmanual` in DM for that group even if you are not a Telegram admin.

### Payment Security
- Only pay through official bot payment links
- Never share payment details in group chat
- Contact admins if payment issues occur
- All payments are processed securely

## Reputation System

### How Points Work
**Earn points for:**
- **+10 points**: Accepted drop in session
- **+5 points**: Quality engagement detected
- **+3 points**: Completing session (signing out)
- **+2 points**: Consistent participation

**Lose points for:**
- **-15 points**: Fake engagement
- **-10 points**: Spam behavior
- **-5 points**: Late signout or no signout
- **-3 points**: Minor rule violations

### Reputation Benefits
- **Higher reputation** = Better standing in community
- **Top users** featured on leaderboard
- **Consistent participants** may get special privileges
- **Good reputation** helps with dispute resolution

### Checking Your Stats
```
/points                  # View your reputation points
/drops                   # See your recent drops
```

## Commands Reference

### Essential Commands
```
/xid @handle            # Set/change Twitter handle
/changexid @handle      # Request change of X/Twitter handle
/myxid                  # View current and pending X handle
/points                 # View reputation points
/drops                  # View recent drops
/leaderboard            # View top users
/support                # Contact support
/manual                 # Read user manual
/rules                  # View group rules
 /custombot             # Request a premium single‑group bot (DM)
```

### Payment Commands
```
/buydrop               # Buy drop permission
/payfine               # Pay fine to unban
/payunmute             # Pay to unmute
/checkpayment          # Check payment status
/pendingpayments       # View pending payments
 /balance              # View your wallet; see group balances for groups you manage or registered
```

### Information Commands
```
/help                   # Get help information
/manual                 # Read the user manual
/rules                  # View group rules
```

## Tips for Success

### Quality Engagement
1. **Be genuine** - Real engagement is more valuable than quantity
2. **Read before reacting** - Understand content before engaging
3. **Add value** - Leave meaningful comments when possible
4. **Be consistent** - Regular participation builds reputation
5. **Follow timing** - Don't rush through engagement

### Session Strategy
1. **Prepare content** - Have quality posts ready to share
2. **Engage first** - React to others before dropping your link
3. **Stay active** - Monitor the session throughout
4. **Sign out properly** - Don't forget to complete the session
5. **Learn from feedback** - Improve based on results

### Building Reputation
1. **Start small** - Focus on quality over quantity initially
2. **Be patient** - Reputation builds over time
3. **Help others** - Support community members
4. **Follow rules** - Avoid violations that hurt reputation
5. **Stay engaged** - Regular participation is key

### Avoiding Problems
1. **Read rules carefully** - Understand what's expected
2. **Don't spam** - Quality over quantity always
3. **Be respectful** - Treat others professionally
4. **Ask questions** - Contact admins if unsure
5. **Stay updated** - Rules and processes may evolve

## Troubleshooting

### Common Issues

#### "Drop Rejected"
**Possible reasons:**
- Not enough reactions (in reaction mode)
- Session not active (in session mode)
- No drop permission (in paid mode)
- Invalid link format
- Already dropped in current session

**Solutions:**
- Check current mode and requirements
- Verify your link format
- Ensure you have necessary permissions
- Wait for next session if applicable

#### "Payment Failed"
**Possible reasons:**
- Insufficient funds
- Payment gateway issues
- Network connectivity problems
- Expired payment link

**Solutions:**
- Check your payment method
- Try different gateway
- Contact payment support
- Create new payment if expired

#### "Can't Set Twitter Handle"
**Possible reasons:**
- Invalid handle format
- Handle already in use
- Bot permissions issue

**Solutions:**
- Use format: `/xid @yourhandle`
- Try without @ symbol: `/xid yourhandle`
- Contact admin if persistent

#### Points Not Updating
**Possible reasons:**
- Engagement not detected as quality
- System processing delay
- Rule violation penalties

**Solutions:**
- Wait for system update (up to 5 minutes)
- Check for any violations
- Contact admin if points missing

### Getting Help
1. **Read documentation** - Check this guide and `/manual`
2. **Ask in group** - Other users may help
3. **Contact admins** - Use proper channels
4. **Be specific** - Describe exact issue and steps taken

### Best Practices
- **Save important messages** - Screenshot confirmations
- **Keep records** - Track your payments and activity
- **Stay informed** - Read group announcements
- **Be patient** - Some processes take time
- **Communicate clearly** - When seeking help

## Advanced Features

### Topic-Specific Participation
Some groups use multiple topics with different rules:
- Check topic-specific requirements
- Each topic may have different modes
- Reputation may be tracked per topic
- Follow topic-specific signout procedures

### Bulk Operations
For power users:
- Plan engagement sessions in advance
- Prepare multiple quality posts
- Schedule participation around peak times
- Track performance across sessions

### Integration Tips
- Connect your analytics tools (if available)
- Export your data for personal tracking
- Use external tools for content planning
- Monitor your engagement metrics

This guide covers everything you need to know to participate successfully. Remember: quality engagement and following the rules are the keys to success in the community!
