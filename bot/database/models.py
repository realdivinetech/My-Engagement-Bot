"""
Database models and schema definitions.
"""


from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Group:
    """Represents a registered group."""
    chat_id: int
    title: str
    joined_at: str
    approved: bool = False


@dataclass
class Topic:
    """Represents a topic/thread in a group."""
    topic_id: int
    group_id: int
    topic_name: str
    mode: str
    approved: bool
    signout_topic_id: Optional[int]
    created_at: str


@dataclass
class Session:
    """Represents an engagement session."""
    id: int
    chat_id: int
    chat_title: str
    start_time: str
    end_time: Optional[str]
    active: bool
    signout_active: bool
    signout_start: Optional[str]
    signout_end: Optional[str]
    start_message_id: Optional[int]
    topic_id: Optional[int] = None


@dataclass
class Drop:
    """Represents a user's link drop."""
    id: int
    session_id: Optional[int]
    chat_id: int
    tg_id: int
    tg_username: str
    x_username: str
    link: str
    timestamp: str
    message_id: Optional[int]
    topic_id: Optional[int]
    bot_message_id: Optional[int]
    accepted: bool
    accepted_at: Optional[str]


@dataclass
class Reaction:
    """Represents a reaction to a drop."""
    id: int
    drop_id: int
    reacted_by_tg_id: int
    reacted_by_tg_username: str
    emoji: str
    reacted_at: str


@dataclass
class Payment:
    """Represents a payment transaction."""
    id: int
    user_id: int
    amount: float
    currency: str
    gateway: str
    invoice_id: str
    status: str
    purpose: str
    chat_id: Optional[int]
    session_id: Optional[int]
    created_at: str
    completed_at: Optional[str]
    metadata: Optional[str]


@dataclass
class Ban:
    """Represents a user ban."""
    id: int
    tg_id: int
    tg_username: str
    x_username: str
    reason: str
    timestamp: str
    chat_id: Optional[int]
    ban_type: str
    fine_amount: Optional[float]
    payment_id: Optional[int]
    expires_at: Optional[str]


@dataclass
class Reputation:
    """Represents user reputation."""
    tg_id: int
    score: int
    last_updated: str


@dataclass
class GroupSettings:
    """Represents group-specific settings."""
    chat_id: int
    reminder_interval: int
    media_only: bool
    default_mode: str
    fine_amount: float
    paid_drop_price: float