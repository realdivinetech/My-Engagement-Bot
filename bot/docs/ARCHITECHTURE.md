# Engagement Bot - System Architecture

## Overview

The Engagement Bot is a modular Telegram bot designed for managing X/Twitter engagement sessions with integrated payment processing.

## Architecture Layers

### 1. Presentation Layer (Handlers)
- **Purpose**: Handle Telegram updates and user interactions
- **Location**: `/bot/handlers/`
- **Components**:
  - `session_handlers.py` - Session commands
  - `topic_handlers.py` - Topic management
  - `payment_handlers.py` - Payment flows
  - `admin_handlers.py` - Admin tools
  - `user_handlers.py` - User commands

### 2. Business Logic Layer (Services)
- **Purpose**: Core business logic and orchestration
- **Location**: `/bot/services/`
- **Components**:
  - `session_service.py` - Session lifecycle management
  - `topic_service.py` - Topic configuration
  - `reputation_service.py` - Reputation calculations
  - `reaction_service.py` - Reaction tracking
  - `notification_service.py` - User notifications

### 3. Integration Layer (Payments)
- **Purpose**: External payment gateway integration
- **Location**: `/bot/payments/`
- **Components**:
  - `base_gateway.py` - Abstract gateway interface
  - `cryptomus.py` - Cryptomus implementation
  - `helket.py` - Helket implementation
  - `payment_service.py` - Payment orchestration

### 4. Data Layer (Database)
- **Purpose**: Data persistence and retrieval
- **Location**: `/bot/database/`
- **Components**:
  - `db_manager.py` - Database operations
  - `models.py` - Data models

### 5. Utility Layer
- **Purpose**: Shared utilities and helpers
- **Location**: `/bot/utils/`
- **Components**:
  - `constants.py` - Constants and enums
  - `validators.py` - Input validation
  - `formatters.py` - Output formatting

## Data Flow

### Session Creation Flow
```
User → /startsession
  ↓
SessionHandlers.cmd_startsession()
  ↓
SessionService.start_session()
  ↓
DatabaseManager.create_session()
  ↓
Response to User
```

### Payment Flow
```
User → /pay
  ↓
PaymentHandlers.cmd_pay()
  ↓
User selects gateway
  ↓
PaymentService.create_payment()
  ↓
CryptomusGateway.create_invoice()
  ↓
DatabaseManager.create_payment()
  ↓
Return payment URL to user
  ↓
User pays externally
  ↓
Webhook/polling checks status
  ↓
PaymentService.process_payment_completion()
  ↓
Unban user, send invite
```

### Reaction Tracking Flow (Links Mode)
```
User drops link
  ↓
MessageHandler detects drop
  ↓
ReactionService.count_user_reactions_since()
  ↓
Check if >= required reactions
  ↓
If YES: Accept drop
If NO: Post pending drop with button
  ↓
Other users react
  ↓
ReactionService.record_reaction()
  ↓
Check count again
  ↓
Auto-accept when threshold met
```

## Database Schema

### Core Tables
- `groups` - Registered groups
- `topics` - Topic configurations
- `sessions` - Engagement sessions
- `drops` - User link drops
- `reactions` - Reaction tracking
- `payments` - Payment records
- `bans` - Ban records
- `reputation` - User reputation scores

### Relationships
```
groups (1) ←→ (N) topics
topics (1) ←→ (N) sessions
sessions (1) ←→ (N) drops
drops (1) ←→ (N) reactions
users (1) ←→ (N) payments
users (1) ←→ (N) bans
```

## Design Patterns

### 1. Service Layer Pattern
- Separates business logic from handlers
- Enables unit testing
- Promotes code reuse

### 2. Repository Pattern
- DatabaseManager acts as repository
- Abstracts data access
- Enables easy database migration

### 3. Strategy Pattern
- PaymentGateway abstract class
- Multiple gateway implementations
- Easy to add new gateways

### 4. Observer Pattern
- Reaction tracking
- Payment status monitoring
- Reputation updates

## Scalability Considerations

### Horizontal Scaling
- Stateless handlers
- Database connection pooling
- Async/await throughout

### Performance Optimizations
- Database indexing on frequently queried fields
- Batch operations for bulk updates
- Caching for reputation scores

### Reliability
- Transaction support for critical operations
- Retry logic for external API calls
- Graceful error handling

## Security

### Authentication
- Admin ID whitelist
- Group approval system
- Topic approval workflow

### Data Protection
- No sensitive data in logs
- Payment details not stored
- API keys in environment variables

### Rate Limiting
- Telegram rate limiter enabled
- Payment request throttling
- Reaction spam detection

## Monitoring

### Logging
- Structured logging throughout
- Log levels: INFO, WARNING, ERROR
- Separate logs for payments

### Metrics (Future)
- Session success rate
- Payment conversion rate
- Average reaction count
- User engagement metrics

## Future Enhancements

1. **Webhook Support** - Replace polling for payments
2. **Redis Caching** - Cache reputation scores
3. **Prometheus Metrics** - Export metrics
4. **Admin Dashboard** - Web interface
5. **Multi-language** - i18n support
6. **Backup System** - Automated database backups

## Technology Stack

- **Language**: Python 3.10+
- **Framework**: python-telegram-bot 22.5
- **Database**: SQLite (aiosqlite)
- **HTTP Client**: aiohttp
- **Payment APIs**: Cryptomus, Helket

## Deployment

### Requirements
- Python 3.10+
- 512MB RAM minimum
- 1GB disk space
- Stable internet connection

### Recommended Setup
- Ubuntu 22.04 LTS
- systemd service
- Nginx reverse proxy (for webhooks)
- Let's Encrypt SSL

---

**Last Updated**: 2025-01-XX  
**Version**: 2.0.0