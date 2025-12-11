# Creator Manual

## Access
- Run `/creatormanual` in bot DM.
- Only the creator (`CREATOR_ID` in environment) can access.

## Core Controls
- `/approvegroup <group_id>` — Approve/register group
- `/setfreegroup <chat_id> <on|off>` — Toggle free mode for a group
- `/adminbalance` — Admin finance panel (DM)
- `/adduserbalance <user_id> <amount>` — Credit a user
- `/addgroupbalance <chat_id> <amount>` — Credit a group

## Policy
- Payment gateways are centrally managed; no gateway setup commands.
- Enforce per-group trials and registrar DM access to `/adminmanual`.
- Keep subscription fee and fines reasonable; adjust per group as needed.

## Support
- `/set_support_username <username>` — Set support contact in DM

