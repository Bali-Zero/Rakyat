"""
NUZANTARA PRIME - Identity Service
User credential and database helpers
"""

import logging

import asyncpg
import bcrypt

from backend.app.core.config import settings

logger = logging.getLogger(__name__)


class IdentityService:
    """Identity Service - user credential and database helpers"""

    def __init__(self) -> None:
        """Initialize Identity Service"""
        self.jwt_secret = settings.jwt_secret_key
        self.jwt_algorithm = settings.jwt_algorithm

        # Warn if using empty secret key
        if not self.jwt_secret:
            logger.warning(
                "⚠️  Empty JWT secret key. Set JWT_SECRET_KEY env var.",
            )

    def get_password_hash(self, password: str) -> str:
        """
        Hash password/PIN using bcrypt nativo

        Args:
            password: Plain text password/PIN

        Returns:
            Hashed password string (utf-8 encoded)
        """
        # Encode string to bytes, hash it, decode back to utf-8 string for DB storage
        pwd_bytes = password.encode("utf-8")
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(pwd_bytes, salt)
        return hashed.decode("utf-8")

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """
        Verify PIN/password against bcrypt hash

        Args:
            plain_password: Plain text password/PIN
            hashed_password: bcrypt hashed password from database

        Returns:
            True if password matches, False otherwise
        """
        # Encode both to bytes and check
        try:
            plain_bytes = plain_password.encode("utf-8")
            hashed_bytes = hashed_password.encode("utf-8")
            return bcrypt.checkpw(plain_bytes, hashed_bytes)
        except Exception as e:
            logger.error("Bcrypt verification failed: %s", type(e).__name__)
            return False

    async def get_db_connection(self) -> asyncpg.Connection:
        """
        Get database connection

        Returns:
            asyncpg.Connection instance
        """
        if not settings.database_url:
            raise ValueError("DATABASE_URL not configured")
        return await asyncpg.connect(settings.database_url)
