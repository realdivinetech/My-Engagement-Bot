# Engagement Bot — Full Documentation (Notion‑Ready)

## Overview
- Telegram bot that automates X/Twitter engagement with sessions, topics, payments, reputation, and admin tools
- Delivers paid drops, ban/unmute appeals with instant auto‑unban/unmute, admin balances, and payouts

> 💡 The bot reduces admin workload, keeps engagement high‑quality, and creates transparent revenue streams.

## Quick Start ✅
- [ ] Add the bot to your Telegram group
- [ ] Grant admin permissions to the bot
- [ ] DM the bot and run `/admin` to select your group
- [ ] Payments are preconfigured centrally; no `/setupgateway`
- [ ] Start your first session with `/startsession`

```bash
# Typical run (local)
python main.py
```

## Payments 💳
- Paid Drops: users buy a slot in DM (`/buydrop`), reply with a link; bot validates and posts or queues for the next session
- Ban Appeal: user pays via `/payfine`; bot auto‑unbans instantly and sends DM confirmation
- Unmute Appeal: user pays via `/payunmute`; bot auto‑lifts mute
- Admin Balance & Payouts: `/adminbalance` (DM), `/requestpayout`, `/checkpayout`, `/approvepayout`
- Pending Payments: `/pendingpayments` (DM) shows group‑scoped pending items
- Webhooks or Polling: confirms via webhook; if unavailable, bot polls payment status periodically

> ✅ Payments run in DM for privacy and safety. Admins see balances and approve payouts in‑bot.

## Sessions & Defaulters ⏱️
- Start/end sessions: `/startsession`, `/endsession`
- Signout period: `/signout` to open, `/stopsignout` to close
- Drop limits: `/setmaxdrops` per session
- Defaulters report: `/defaulters`; enforce via `/warndefaulters`, `/mutedefaulters`, `/bandefaulters`

> 🔍 Audit tools help track who dropped vs signed out and enforce fairness.

## Topics & Links Mode 🧩
- Manage topics: `/topics` (group), `/setsignout`, `/removetopicmode`
- Mode & reactions: `/settopicmode` and `/setlinkscount` (e.g., `links:20`)
- Bot validates links and reposts structured posts in links mode

## Quality & Anti‑Abuse 🛡️
- Removes duplicate links within sessions
- Strips tracking query parameters from links
- XID verification: posted link handle must match user’s registered XID; inconsistent drops are removed
- Users can update XID via `/changexid`

> 🔒 Admin actions respect Telegram admin role and `ADMIN_IDS` for privileged commands.

## Admin Commands (DM unless noted)
- Panel & docs: `/admin`, `/adminmenu`, `/admincommands`, `/adminmanual`, `/superadminmanual`
- Group & topics: `/approvegroup`, `/topics` (groups), `/settopicmode`, `/setsignout`, `/removetopicmode`, `/setlinkscount`
- Sessions: `/startsession`, `/endsession`, `/signout`, `/stopsignout`, `/sessionstats`, `/defaulters`
- Reports: `/summary`, `/getdroplist`, `/export`, `/audit`, `/sessionhistory`, `/stats`, `/scam`
- Reputation: `/userpoint`, `/addpoints`
- Defaulters & warnings: `/warndefaulters`, `/mutedefaulters`, `/bandefaulters`, `/warn`, `/removewarn`
- Payments admin: `/pendingpayments`, `/adminbalance`, `/requestpayout`, `/checkpayout`, `/approvepayout`, `/setfinanceadmin`, `/setfine`, `/setmutefine`, `/setdroppayment`
- Support: `/set_support_username` (DM)

## User Commands
- Basics: `/start`, `/help`, `/manual`, `/rules`, `/commands`, `/support`
- IDs & stats: `/getgroupid`, `/points`, `/drops`, `/myxid`, `/leaderboard`, `/changexid`
- Payments (DM): `/buydrop`, `/checkpayment`, `/payfine`, `/payunmute`, `/pay`
- Appeal: `/appeal`

## Configuration ⚙️
- Environment:
  - `BOT_TOKEN`, `ADMIN_IDS`, `DATABASE_PATH`
  - Optional `WEBHOOK_PORT` when enabling webhooks
- Permissions:
  - Bot must be group admin for moderation, bans, and cleanups
  - Admin‑only actions restricted to Telegram admins or `ADMIN_IDS`
- Database:
  - Migrations apply automatically on startup
  - To reset, delete the SQLite file at `DATABASE_PATH` and restart

```env
BOT_TOKEN=your_bot_token
ADMIN_IDS=123456789,987654321
DATABASE_PATH=./data/bot.db
WEBHOOK_PORT=8080  # optional
```

## Troubleshooting 🧰
- Payments not confirming
  - Use `/checkpayment <invoice>` or view `/pendingpayments`
  - Ensure webhook is reachable or rely on built‑in polling
- Commands not responding
  - Confirm bot has admin rights; reselect group in `/admin`
- Database reset
  - Delete `DATABASE_PATH` file and restart; migrations reapply cleanly

## FAQ ❓
- Can users buy drops anytime?
  - Yes. If no session is active, drops are queued and posted on start
- Do payments require webhooks?
  - No; webhooks preferred, but polling is built in
- Can admins withdraw funds?
  - Yes. Request, check, and approve payouts in‑bot
- How are defaulters handled?
  - Automated detection, audit, and one‑tap warn/mute/ban tools

## Support 📞
- Set public support username: `/set_support_username` (DM)
- Users DM `/support` for assistance

## Technical References
- Handler registration & commands: `main.py`
- Migrations & DB init: `bot/database/db.py`, `bot/database/db_manager.py`
- Admin permission checks: `bot/utils/admin_check.py`
- Callback routing & tokens: `bot/handlers/callback_handlers.py`
- Auto‑unban/unmute logic: `bot/services/ban_service.py`

> 📄 Copy this page directly into Notion — headings, checklists, callouts, and code blocks import cleanly.
