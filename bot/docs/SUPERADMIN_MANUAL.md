# Superadmin Manual

## Access
- Run `/superadminmanual` in bot DM.
- Superadmins are defined by `ADMIN_IDS` in environment.

## Finance
- `/adminbalance` — Admin/group balances (DM)
- `/requestpayout` — Request payout
- `/checkpayout <id>` — Check payout status
- `/approvepayout <id>` — Approve payout request

## Payments & Credits
- `/setfreegroup <chat_id> <on|off>` — Toggle free mode for a group
- `/adduserbalance <user_id> <amount>` — Credit user wallet
- `/addgroupbalance <chat_id> <amount>` — Credit group balance

## Groups
- `/approvegroup` — Approve/register group (DM with `<group_id>` or in group)

## Policy
- Payment gateways are centrally managed; do not use gateway setup commands.
- Per-group trials start when the bot is added as admin; subscriptions are enforced per group.

## Support
- `/set_support_username <username>` — Set public support contact in DM

