# Admin Manual

## Access
- Run `/adminmanual` in bot DM.
- Group registrars (users who added the bot to a group) can access `/adminmanual` in DM even if not Telegram group admins.
- Admin-only actions still require Telegram admin rights in the target group.

## Core Concepts
- Per-group 7‑day trial starts when the bot is added as admin.
- Subscriptions and free mode are enforced per group.
- Payments and balances are handled in bot DM.

## Key Commands
- `/admin` — DM admin panel
- `/approvegroup` — Approve/register group (group or DM with `<group_id>`)
- `/topics` — Manage topics and modes
- `/settopicmode <topic_id> <mode>` — `session` or `links:N`
- `/setsignout <topic_id> <signout_topic_id>` — Configure signout topic
- `/setlinkscount <topic_id> <count>` — Reaction requirement (links mode)
- `/setmaxdrops <count>` — Max drops per session (session mode)
- `/startsession` — Start session
- `/endsession` — End session
- `/signout` — Start signout period
- `/stopsignout` — Stop signout period
- `/summary`, `/audit`, `/getdroplist`, `/sessionhistory` — Session tools
- `/export`, `/clearsession` — Export/clear session data
- `/warn`, `/removewarn` — Warnings
- `/warndefaulters`, `/mutedefaulters`, `/bandefaulters` — Defaulter management
- `/ban`, `/unban`, `/mute`, `/unmute`, `/appeal` — Ban/mute workflows

## Payments
- `/balance` — View user wallet; see group balances for groups you manage or registered
- `/adminbalance` — Admin finance panel in DM
- `/pendingpayments` — View pending payments
- `/setfine <amount>` — Ban appeal fine for the current group
- `/setmutefine <amount>` — Unmute appeal fine (if used)
- `/setdroppayment <amount>` — Paid drop price for the current group

## Notes
- Gateways are centrally managed; no setup commands in this deployment.
- Use DM for payment flows and finance tools.

