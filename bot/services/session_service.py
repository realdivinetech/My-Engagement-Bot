"""
Session management service.
"""

import logging
from typing import Optional, Tuple, List, Dict, Any, Union
from ..database.db_manager import DatabaseManager
from ..database.models import Session as SessionModel


logger = logging.getLogger(__name__)


class SessionService:
    """Manages engagement sessions."""

    def __init__(self, db: DatabaseManager):
        """
        Initialize session service.

        Args:
            db: Database manager instance
        """
        self.db = db

    async def start_session(
        self, chat_id: int, chat_title: str, topic_id: Optional[int] = None
    ) -> int:
        """
        Start a new engagement session.

        Args:
            chat_id: Group chat ID
            chat_title: Group title
            topic_id: Optional topic ID for topic-specific sessions

        Returns:
            Session ID
        """
        # Create a new session row and return its DB id
        session_id = await self.db.create_session(chat_id, chat_title, topic_id)
        logger.info(f"Started session {session_id} in chat {chat_id}, topic {topic_id}")
        return session_id

    async def end_session(
        self, session_id: Union[int, SessionModel], chat_id: Optional[int] = None
    ) -> None:
        """
        End an active session.

        Args:
            session_id: Session ID to end
            chat_id: Group chat ID
        """
        sid = session_id.id if hasattr(session_id, "id") else session_id
        await self.db.end_session(sid)
        try:
            await self.db.rollover_scam_to_last(int(sid))
        except Exception:
            pass
        logger.info(f"Ended session {sid} in chat {chat_id}")

    async def get_active_session(
        self, chat_id: int, topic_id: Optional[int] = None
    ) -> Optional[SessionModel]:
        """
        Get active session ID for a chat/topic.

        Args:
            chat_id: Group chat ID
            topic_id: Optional topic ID

        Returns:
            Session ID or None
        """
        # Prefer the object-returning helper; keep compatibility if not present
        try:
            if hasattr(self.db, "get_active_session_obj"):
                return await self.db.get_active_session_obj(chat_id, topic_id)
            return await self.db.get_active_session(chat_id, topic_id)
        except Exception:
            return None

    async def is_session_active(
        self, chat_id: int, topic_id: Optional[int] = None
    ) -> bool:
        """
        Check if a session is active.

        Args:
            chat_id: Group chat ID
            topic_id: Optional topic ID

        Returns:
            True if session is active
        """
        session = await self.get_active_session(chat_id, topic_id)
        return session is not None

    async def get_relevant_session(
        self, chat_id: int, topic_id: Optional[int] = None
    ) -> Tuple[Optional[SessionModel], Optional[str]]:
        try:
            try:
                if hasattr(self.db, "get_signout_active_session_obj"):
                    s_signout = await self.db.get_signout_active_session_obj(chat_id)
                else:
                    s_signout = await self.db.get_signout_active_session(chat_id)
            except Exception:
                s_signout = None
            if s_signout:
                return s_signout, "signout period"

            try:
                if hasattr(self.db, "get_last_concluded_session_obj"):
                    s_last = await self.db.get_last_concluded_session_obj(chat_id)
                else:
                    s_last = await self.db.get_last_concluded_session(chat_id)
            except Exception:
                s_last = None
            if s_last:
                return s_last, "last concluded session"

            s_active = await self.get_active_session(chat_id, topic_id)
            if s_active:
                return s_active, "current session"

            return None, None
        except Exception:
            return None, None

    async def record_signout(
        self,
        chat_id: int,
        user_id: int,
        session_id: Union[int, SessionModel],
        topic_id: Optional[int] = None,
    ) -> bool:
        """Record that a user has signed out (done) for a session.

        Returns True if recorded, False if already signed out or error.
        """
        try:
            # Check existing signout
            # allow passing Session dataclass or session id
            sid = session_id.id if hasattr(session_id, "id") else session_id
            existing = await self.db.get_user_signout(sid, chat_id, user_id)
            if existing:
                return False

            # Look up username by Telegram ID if available
            tg_username = None
            try:
                user_row = await self.db.get_user_by_id(user_id)
                tg_username = user_row.get("tg_username") if user_row else None
            except Exception:
                tg_username = None

            ok = await self.db.add_signout(sid, chat_id, user_id, tg_username or "")
            return ok
        except Exception as e:
            logger.error(f"Error recording signout: {e}")
            return False

    async def get_session_defaulters(
        self, chat_id: int, session_id: Union[int, SessionModel]
    ) -> List[Dict[str, Any]]:
        """Return list of defaulters (users who dropped but didn't sign out)."""
        try:
            sid = session_id.id if hasattr(session_id, "id") else session_id
            drops = await self.db.get_drops_by_session(sid, chat_id)
            droppers = {d["tg_id"]: d for d in drops if "tg_id" in d}
            signouts = await self.db.get_session_signouts(sid, chat_id)
            signed_out_ids = {
                s.get("tg_id") for s in signouts if s.get("tg_id") is not None
            }
            defaulters = [
                {"user_id": uid, "username": droppers[uid].get("tg_username")}
                for uid in droppers
                if uid not in signed_out_ids
            ]
            return defaulters
        except Exception as e:
            logger.error(f"Error getting session defaulters: {e}")
            return []

    async def get_session_stats(
        self, chat_id: int, session_id: Union[int, SessionModel]
    ) -> Dict[str, int]:
        """Return basic stats for a session: total_drops, total_signouts, defaulters_count."""
        try:
            sid = session_id.id if hasattr(session_id, "id") else session_id
            drops = await self.db.get_drops_by_session(sid, chat_id)
            signouts = await self.db.get_session_signouts(sid, chat_id)
            total_drops = len(drops)
            total_signouts = len(signouts)
            defaulters = await self.get_session_defaulters(chat_id, sid)
            # Fallback if data lacks tg_id keys
            if not defaulters and (
                not any("tg_id" in d for d in drops)
                or not any("tg_id" in s for s in signouts)
            ):
                defaulters_count = max(0, total_drops - total_signouts)
            else:
                defaulters_count = len(defaulters)
            return {
                "total_drops": total_drops,
                "total_signouts": total_signouts,
                "defaulters_count": defaulters_count,
            }
        except Exception as e:
            logger.error(f"Error getting session stats: {e}")
            return {"total_drops": 0, "total_signouts": 0, "defaulters_count": 0}
