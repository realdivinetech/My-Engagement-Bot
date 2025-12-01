"""
Lightweight migrations runner for the engagement bot.
Provides `migrate_db(db_path)` to apply SQL files from `migrations/` in order.
"""

import os
import logging
import aiosqlite

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = os.path.join(os.path.dirname(__file__), "migrations")


async def migrate_db(db_path: str) -> None:
    """Apply pending SQL migrations from the migrations directory.

    Migrations are applied in lexicographic order. Applied migrations are
    recorded in a `schema_migrations` table.
    """
    try:
        os.makedirs(MIGRATIONS_DIR, exist_ok=True)

        use_uri = isinstance(db_path, str) and db_path.startswith("file:")
        async with aiosqlite.connect(db_path, uri=use_uri) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            # Ensure migration tracking table
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL UNIQUE,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """
            )
            await db.commit()

            # Get already applied
            applied = set()
            async with db.execute("SELECT filename FROM schema_migrations") as cursor:
                rows = await cursor.fetchall()
                applied = {r[0] for r in rows}

            files = sorted(
                [f for f in os.listdir(MIGRATIONS_DIR) if f.endswith(".sql")]
            )

            for fname in files:
                if fname in applied:
                    logger.debug(f"Migration already applied: {fname}")
                    continue

                path = os.path.join(MIGRATIONS_DIR, fname)
                logger.info(f"Applying migration: {fname}")
                with open(path, "r", encoding="utf-8") as fh:
                    sql = fh.read()

                # Execute the SQL script
                try:
                    await db.executescript(sql)
                    await db.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (?)", (fname,)
                    )
                    await db.commit()
                    logger.info(f"Applied migration: {fname}")
                except Exception as e:
                    logger.error(f"Failed applying migration {fname}: {e}")
                    raise

    except Exception as e:
        logger.error(f"Migration error: {e}")
        raise
