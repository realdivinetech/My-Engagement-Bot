"""
Payment gateway configuration management.
Stores admin-configured payment gateway credentials in database.
"""

import aiosqlite
import logging
from typing import Optional, Dict, Any
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class PaymentConfigManager:
    """Manages payment gateway configurations in database."""

    def __init__(self, db_file: str):
        """
        Initialize payment config manager.

        Args:
            db_file: Path to SQLite database file
        """
        self.db_file = db_file

    async def init_payment_config_table(self):
        """Initialize payment configuration table."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS payment_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    gateway_name TEXT NOT NULL UNIQUE,
                    api_key TEXT,
                    merchant_id TEXT,
                    shop_id TEXT,
                    test_mode INTEGER DEFAULT 1,
                    enabled INTEGER DEFAULT 0,
                    configured_by INTEGER,
                    configured_at TEXT,
                    last_updated TEXT,
                    metadata TEXT
                );
            """
            )
            await db.commit()
            logger.info("Payment config table initialized")

    async def set_gateway_config(
        self, gateway_name: str, config_data: Dict[str, Any], admin_id: int
    ) -> bool:
        """
        Set or update gateway configuration.

        Args:
            gateway_name: Gateway name (cryptomus/heleket)
            config_data: Configuration data dict
            admin_id: Admin user ID who configured it

        Returns:
            Success status
        """
        try:
            now = datetime.now(timezone.utc).isoformat()

            async with aiosqlite.connect(self.db_file, timeout=30) as db:
                # Check if config exists
                cur = await db.execute(
                    "SELECT id FROM payment_configs WHERE gateway_name=?",
                    (gateway_name,),
                )
                exists = await cur.fetchone()

                if exists:
                    # Update existing config
                    await db.execute(
                        """
                        UPDATE payment_configs 
                        SET api_key=?, merchant_id=?, shop_id=?, test_mode=?, 
                            enabled=?, configured_by=?, last_updated=?, metadata=?
                        WHERE gateway_name=?
                    """,
                        (
                            config_data.get("api_key"),
                            config_data.get("merchant_id"),
                            config_data.get("shop_id"),
                            int(config_data.get("test_mode", True)),
                            int(config_data.get("enabled", True)),
                            admin_id,
                            now,
                            (
                                None
                                if not config_data.get("metadata")
                                else str(config_data.get("metadata"))
                            ),
                            gateway_name,
                        ),
                    )
                else:
                    # Insert new config
                    await db.execute(
                        """
                        INSERT INTO payment_configs 
                        (gateway_name, api_key, merchant_id, shop_id, test_mode, 
                         enabled, configured_by, configured_at, last_updated, metadata)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (
                            gateway_name,
                            config_data.get("api_key"),
                            config_data.get("merchant_id"),
                            config_data.get("shop_id"),
                            int(config_data.get("test_mode", True)),
                            int(config_data.get("enabled", True)),
                            admin_id,
                            now,
                            now,
                            (
                                None
                                if not config_data.get("metadata")
                                else str(config_data.get("metadata"))
                            ),
                        ),
                    )

                await db.commit()
                logger.info(f"Gateway {gateway_name} configured by admin {admin_id}")
                return True

        except Exception as e:
            logger.error(f"Error setting gateway config: {e}")
            return False

    async def get_gateway_config(self, gateway_name: str) -> Optional[Dict[str, Any]]:
        """
        Get gateway configuration.

        Args:
            gateway_name: Gateway name

        Returns:
            Configuration dict or None
        """
        try:
            async with aiosqlite.connect(self.db_file, timeout=30) as db:
                cur = await db.execute(
                    """
                    SELECT api_key, merchant_id, shop_id, test_mode, enabled, 
                           configured_by, configured_at, last_updated, metadata
                    FROM payment_configs
                    WHERE gateway_name=?
                """,
                    (gateway_name,),
                )

                row = await cur.fetchone()
                if not row:
                    return None

                return {
                    "gateway_name": gateway_name,
                    "api_key": row[0],
                    "merchant_id": row[1],
                    "shop_id": row[2],
                    "test_mode": bool(row[3]),
                    "enabled": bool(row[4]),
                    "configured_by": row[5],
                    "configured_at": row[6],
                    "last_updated": row[7],
                    "metadata": row[8],
                }

        except Exception as e:
            logger.error(f"Error getting gateway config: {e}")
            return None

    async def get_all_gateway_configs(self) -> Dict[str, Dict[str, Any]]:
        """
        Get all gateway configurations.

        Returns:
            Dict mapping gateway names to their configs
        """
        try:
            async with aiosqlite.connect(self.db_file, timeout=30) as db:
                cur = await db.execute(
                    """
                    SELECT gateway_name, api_key, merchant_id, shop_id, test_mode, 
                           enabled, configured_by, configured_at, last_updated, metadata
                    FROM payment_configs
                """
                )

                rows = await cur.fetchall()
                configs = {}

                for row in rows:
                    configs[row[0]] = {
                        "gateway_name": row[0],
                        "api_key": row[1],
                        "merchant_id": row[2],
                        "shop_id": row[3],
                        "test_mode": bool(row[4]),
                        "enabled": bool(row[5]),
                        "configured_by": row[6],
                        "configured_at": row[7],
                        "last_updated": row[8],
                        "metadata": row[9],
                    }

                return configs

        except Exception as e:
            logger.error(f"Error getting all gateway configs: {e}")
            return {}

    async def enable_gateway(self, gateway_name: str, enabled: bool = True) -> bool:
        """
        Enable or disable a gateway.

        Args:
            gateway_name: Gateway name
            enabled: Enable status

        Returns:
            Success status
        """
        try:
            now = datetime.now(timezone.utc).isoformat()

            async with aiosqlite.connect(self.db_file, timeout=30) as db:
                cursor = await db.execute(
                    """
                    UPDATE payment_configs 
                    SET enabled=?, last_updated=?
                    WHERE gateway_name=?
                """,
                    (int(enabled), now, gateway_name),
                )
                await db.commit()
                return cursor.rowcount > 0

        except Exception as e:
            logger.error(f"Error enabling/disabling gateway: {e}")
            return False

    async def delete_gateway_config(self, gateway_name: str) -> bool:
        """
        Delete gateway configuration.

        Args:
            gateway_name: Gateway name

        Returns:
            Success status
        """
        try:
            async with aiosqlite.connect(self.db_file, timeout=30) as db:
                await db.execute(
                    "DELETE FROM payment_configs WHERE gateway_name=?", (gateway_name,)
                )
                await db.commit()
                logger.info(f"Gateway {gateway_name} config deleted")
                return True

        except Exception as e:
            logger.error(f"Error deleting gateway config: {e}")
            return False

    async def is_gateway_configured(self, gateway_name: str) -> bool:
        """
        Check if gateway is configured and enabled.

        Args:
            gateway_name: Gateway name

        Returns:
            True if configured and enabled
        """
        config = await self.get_gateway_config(gateway_name)
        if not config:
            return False

        # Check if required fields are set
        if gateway_name == "cryptomus":
            return bool(
                config.get("api_key")
                and config.get("merchant_id")
                and config.get("enabled")
            )
        elif gateway_name == "heleket":
            return bool(
                config.get("api_key")
                and config.get("shop_id")
                and config.get("enabled")
            )

        return False
