# Engagement Bot - Complete System

A comprehensive Telegram bot for managing X/Twitter engagement sessions with payment integration, topic support, and advanced user management.

## 🚀 Quick Start

### 1. Installation
```bash
git clone <repository>
cd engagement-bot
pip install -r requirements.txt
```

### 2. Configuration
```bash
cp .env.example .env
# Edit .env with your settings
```

### 3. Required Environment Variables
```env
# Essential Settings
BOT_TOKEN=your_telegram_bot_token
ADMIN_IDS=123456789,987654321  # Comma-separated admin user IDs

# Webhook (optional for server deployments)
WEBHOOK_PORT=8080
```

### 4. Run the Bot
```bash
python main.py
```

## 📋 Configuration Explained

### Admin System
- **ADMIN_IDS**: Comma-separated list of Telegram user IDs who have admin access
- Admins can use all admin commands regardless of Telegram group admin status
- Bot also respects Telegram group admin permissions

### Payment Settings (Admin Configurable)
- **Fine Amount**: Amount users pay to appeal bans (default: $5.00)
- **Drop Payment**: Amount for paid drop permission (default: $6.00)
- Admins can change these with `/setfine` and `/setdroppayment`

### Session Settings (Admin Configurable)
- **Max Drops Per Session**: How many drops each user can make (default: 1)
- **Session Timeout**: Auto-end sessions after X minutes (default: 60 min, 0 = disabled)
- Admins can change with `/setmaxdrops` and `/setsessiontimeout`

### Webhook Configuration (Optional)
- Only needed for production deployment on servers
- **WEBHOOK_URL**: Your server's webhook endpoint
- **WEBHOOK_PORT**: Port for webhook server
- If not set, bot uses polling (fine for most use cases)

### Security Configuration
- **SECRET_KEY**: Used for payment signature verification
- Change from default for production use

## 🎯 Bot Modes

### 1. Session Mode (Default)
- Admins manually start/end sessions
- Users drop links during active sessions
- Requires signout in designated topic
- Traditional engagement tracking

### 2. Links Mode (links:N)
- Admins set reaction requirement N (e.g., `links:20`)
- Automatic reaction counting
- No manual session management
- Continuous engagement

### 3. Paid Mode
- Users pay for drop permission
- One-time payment per session
- Automatic permission management

## 🔧 Admin Commands

### Basic Admin Commands
```
/admin                    # Admin control panel
/admincommands            # List all admin commands
/adminmanual              # Admin manual summary
/stats                    # Show bot stats (group scope)
/setfine 5.00             # Set ban appeal fine
/setdroppayment 6.00      # Set paid drop price
/setmaxdrops 2            # Set max drops per session
/scam                     # Review last session scam attempts
```

### User Command Index
```
/commands                # List all user commands and rules
/manual                  # User guide
/rules                   # Group rules
/support                 # Contact support (if configured)
```

### Session Management
```
/startsession            # Start engagement session
/endsession              # End current session
/defaulters              # Show users who didn't sign out
/sessionstats            # View session statistics
```

### Topic Management
```
/topics                           # View all topics
/settopicmode <topic_id> <mode>   # Configure topic
/setsignout <topic_id> <signout_topic_id>  # Set signout topic
/setlinkscount <topic_id> <count> # Set reaction requirement (links mode)
/removetopicmode <topic_id>       # Remove topic configuration
```

### Ban Management
```
/ban @username reason [days]      # Ban user (temp or permanent)
/unban @username                  # Unban user
```

### Defaulter Management
```
/warndefaulters                  # Warn all defaulters
/mutedefaulters [days]          # Temporarily restrict defaulters
/bandefaulters [days]           # Ban/kick defaulters (optional temp)
```

## 👤 User Commands

### Basic Commands
```
/commands               # List all user commands
/xid @yourhandle         # Set Twitter handle
/points                  # View reputation points
/drops                   # View recent drops
/manual                 # User guide
/rules                  # Group rules
```

### Payment Commands
```
/buydrop                 # Buy drop permission
/payfine                 # Pay fine to unban
/payunmute               # Pay to unmute
/checkpayment            # Check payment status
/pendingpayments         # View pending payments
/balance                 # View your wallet; see group balances for groups you manage or registered
/adminbalance            # Admin/group balances panel (DM)
```

## 🏗️ Architecture

### File Structure
```
/
├── main.py                    # Bot entry point
├── config.py                  # Configuration & admin IDs
├── bot/
│   ├── handlers/              # Command & message handlers
│   ├── services/              # Business logic
│   ├── database/              # Database operations
│   ├── payments/              # Payment integrations
│   ├── utils/                 # Utilities & helpers
│   ├── tests/                 # Test suite
│   └── docs/                  # Documentation
```

### Key Components
- **Handlers**: Process commands and messages
- **Services**: Business logic (sessions, payments, bans)
- **Database**: SQLite with async operations
- **Payments**: Heleket integration
- **Utils**: Validation, formatting, admin checks

## 💳 Payment Integration

### Supported Gateway
- **Heleket**: Multi-currency payments

### Payment Flows
1. **Ban Appeals**: Users pay fine to lift bans
2. **Paid Drops**: Users buy drop permission
3. **Automatic Processing**: Payments verified and processed automatically

## 🧪 Testing

### Run Tests
```bash
# Install test dependencies first
pip install pytest pytest-asyncio pytest-mock

# Run all tests
python -m pytest bot/tests/ -v

# Run specific test file
python -m pytest bot/tests/test_sessions.py -v
```

### Test Coverage
- Session management
- Payment processing
- Reaction tracking
- Reputation system
- Topic management

## 📚 Documentation

### Complete Guides
- **Admin Guide**: `bot/docs/ADMIN_GUIDE.md` - Complete admin manual
- **User Guide**: `bot/docs/USER_GUIDE.md` - User instructions
- **API Documentation**: `bot/docs/API.md` - Payment API details
- **Architecture**: `bot/docs/ARCHITECHTURE.md` - System design

## 🔧 Setup.py Purpose

The `setup.py` file serves several important functions:

### 1. Package Installation
```bash
pip install -e .  # Install in development mode
pip install .     # Install normally
```

### 2. Dependency Management
- Automatically installs all required packages
- Ensures consistent dependency versions
- Manages Python version requirements

### 3. Distribution
- Allows packaging for PyPI distribution
- Creates installable wheels and source distributions
- Enables `pip install engagement-bot`

### 4. Entry Points
- Creates console command: `engagement-bot`
- Allows running bot with simple command after installation

### 5. Metadata
- Package information (name, version, author)
- License and compatibility information
- Long description for package repositories

## 🚀 Production Deployment

### Using Polling (Recommended for most users)
```bash
# Just run the bot - it will use polling
python main.py
```

### Using Webhooks (For advanced server deployments)
```bash
# Set webhook environment variables
export WEBHOOK_URL=https://yourdomain.com/webhook
export WEBHOOK_PORT=8443

# Run with webhook
python main.py
```

### Docker Deployment
```dockerfile
FROM python:3.10-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "main.py"]
```

## 🛠️ Troubleshooting

### Common Issues
1. **Bot not responding**: Check BOT_TOKEN and admin permissions
2. **Payment failures**: Verify gateway API keys
3. **Database errors**: Ensure write permissions for database file
4. **Import errors**: Install all requirements: `pip install -r requirements.txt`

### Debug Mode
```bash
export LOG_LEVEL=DEBUG
python main.py
```

## 📈 Features Summary

### ✅ Implemented Features
- Complete modular architecture (25+ files)
- Admin system with configurable settings
- Topic mode with approval workflow
- Reaction-based engagement (20/30 links)
 - Payment integration (Heleket)
- Ban management with payment appeals
- User reputation system
- Comprehensive documentation
- Full test suite
- Production-ready deployment

### 🎯 Key Benefits
- **Maintainable**: Clean, modular code structure
- **Scalable**: Handles multiple groups and topics
- **Configurable**: Admins control all settings
- **Secure**: Proper admin checks and payment verification
- **User-friendly**: Clear commands and documentation
- **Production-ready**: Complete deployment setup

This bot transforms your original 4000-line monolith into a professional, maintainable system while preserving all functionality and adding powerful new features!`

**realdivinetech**
