"""
NUZANTARA PRIME - Identity Service
Business logic for authentication and user management
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

import asyncpg
import bcrypt
import jwt

from backend.app.core.config import settings
from backend.app.modules.identity.models import User
from backend.app.utils.service_accounts import is_group_staff
from backend.services.pii.violation_store import hash_subject

logger = logging.getLogger(__name__)


class IdentityService:
    """
    Identity Service - Authentication and user management

    Replicates the exact login flow from Node.js backend (team-login.ts)
    """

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
            logger.error("Bcrypt verification failed: %s", e)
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

    async def authenticate_user(self, email: str, pin: str) -> User | None:
        """
        Authenticate user by email and PIN

        Args:
            email: User email address
            pin: User PIN (4-8 digits)

        Returns:
            User object if authentication succeeds, None for a refused
            sign-in (unknown, inactive, locked, group staff or wrong PIN).
            A database or schema error propagates instead: the route answers
            its generic 500 and the failure is not recorded against the
            shared attempt budget.
        """
        # Validate PIN format (4-8 digits, same as Node.js)
        if not pin or not pin.isdigit() or len(pin) < 4 or len(pin) > 8:
            logger.warning("Invalid PIN format for %s", email)
            return None

        conn = None
        try:
            conn = await self.get_db_connection()

            # Query user (case-insensitive email, same as Node.js)
            # Note: Using full_name and active in SQL, mapped to name and is_active in Python model
            # A soft-deleted CRM client must not be able to sign in, same rule
            # as the main login: the LEFT JOIN keeps staff rows (no client
            # link) untouched, and a linked client with deleted_at set falls
            # through to the same generic None as an unknown user.
            query = """
                SELECT tm.id, tm.full_name as name, tm.email, tm.pin_hash, tm.role,
                       tm.department, tm.language, tm.personalized_response,
                       tm.active as is_active, tm.last_login,
                       tm.failed_attempts, tm.locked_until, tm.created_at, tm.updated_at
                FROM team_members tm
                LEFT JOIN clients c ON c.id = tm.linked_client_id
                WHERE LOWER(tm.email) = LOWER($1) AND tm.active = true
                  AND (tm.linked_client_id IS NULL OR c.deleted_at IS NULL)
            """

            row = await conn.fetchrow(query, email)

            if not row:
                logger.warning("User not found or inactive: %s", email)
                return None

            if is_group_staff(row["role"]):
                logger.warning("Group staff account refused for PIN login: %s", email)
                return None

            # Check if account is locked
            if row["locked_until"] and row["locked_until"] > datetime.now(timezone.utc):
                logger.warning(f"Account locked until {row['locked_until']} for {email}")
                return None

            # Verify PIN
            pin_hash_from_db = row["pin_hash"]
            logger.info(
                f"🔍 Verifying PIN for {email}, hash length: {len(pin_hash_from_db)}, hash prefix: {pin_hash_from_db[:20] if pin_hash_from_db else 'None'}",
            )

            if not self.verify_password(pin, pin_hash_from_db):
                # Increment failed attempts
                await conn.execute(
                    """
                    UPDATE team_members
                    SET failed_attempts = failed_attempts + 1,
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    row["id"],
                )
                logger.warning("❌ Invalid PIN for %s (hash verification failed)", email)
                return None

            logger.info("✅ PIN verified successfully for %s", email)

            # Reset failed attempts on successful login
            await conn.execute(
                """
                UPDATE team_members
                SET failed_attempts = 0,
                    locked_until = NULL,
                    last_login = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                """,
                row["id"],
            )

            # Create User object from database row
            # Note: Query already maps full_name -> name and active -> is_active
            user = User(
                id=str(row["id"]),  # Ensure string type
                name=row["name"],  # Already mapped from full_name in query
                email=row["email"],
                pin_hash=row["pin_hash"],
                role=row["role"],
                department=row["department"],
                language=row["language"] or "en",
                personalized_response=row["personalized_response"] or False,
                is_active=row["is_active"],  # Already mapped from active in query
                last_login=row["last_login"],
                failed_attempts=0,  # Reset after successful login
                locked_until=None,  # Reset after successful login
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

            logger.info(f"✅ User authenticated: {user.name} ({user.email})")
            return user

        except Exception as e:
            logger.error(
                "Authentication error for user_hash=%s: type=%s",
                hash_subject(email),
                type(e).__name__,
            )
            raise
        finally:
            if conn:
                await conn.close()

    def create_access_token(self, user: User, session_id: str) -> str:
        """
        Create JWT access token (exactly matching Node.js format)

        Args:
            user: Authenticated User object
            session_id: Session identifier

        Returns:
            JWT token string
        """
        now = datetime.now(timezone.utc)
        expiration = now + timedelta(hours=settings.jwt_access_token_expire_hours)

        payload = {
            "sub": user.id,  # Standard Subject claim
            "userId": user.id,  # Node.js uses "userId" not "id"
            "email": user.email,
            "role": user.role,
            "department": user.department,
            "sessionId": session_id,
            "exp": int(expiration.timestamp()),  # JWT exp claim (Unix timestamp)
            "iat": now.timestamp(),
            "jti": str(uuid.uuid4()),
            "type": "access",
        }

        # Generate token with same secret and algorithm as Node.js
        return jwt.encode(payload, self.jwt_secret, algorithm=self.jwt_algorithm)

    def get_permissions_for_role(self, role: str) -> list[str]:
        """
        Get permissions based on role (matches Node.js logic)

        Args:
            role: User role string

        Returns:
            List of permission strings
        """
        permissions_map: dict[str, list[str]] = {
            "CEO": ["all", "admin", "finance", "hr", "tech", "marketing"],
            "Board Member": ["all", "finance", "hr", "tech", "marketing"],
            "AI Bridge/Tech Lead": ["all", "tech", "admin", "finance"],
            "Executive Consultant": ["setup", "finance", "clients", "reports"],
            "Specialist Consultant": ["setup", "clients", "reports"],
            "Junior Consultant": ["setup", "clients"],
            "Crew Lead": ["setup", "clients", "team"],
            "Tax Manager": ["tax", "finance", "reports", "clients"],
            # 2026-10-20: Manager title, full perimeter
            "Manager": ["all", "setup", "tax", "finance", "hr", "reports", "clients", "team"],
            # 2026-10-20: finance & client services — sees everything, manages no practice
            "Finance & Client Services Coordinator": ["finance", "clients", "reports"],
            # reorganisation 2026-11-09
            "Direktur": ["setup", "tax", "finance", "reports", "clients", "team"],
            "Tax Supervisor": ["tax", "finance", "reports", "clients"],
            "Tax Responsible": ["setup", "tax", "reports", "clients"],
            "Senior Consultant": ["setup", "finance", "clients", "reports"],
            "Tax Expert": ["tax", "reports", "clients"],
            "Tax Consultant": ["tax", "clients"],
            "Tax Care": ["tax", "clients"],
            "Marketing Specialist": ["marketing", "clients", "reports"],
            "Marketing Advisory": ["marketing", "clients"],
            "Reception": ["clients", "appointments"],
            "External Advisory": ["clients", "reports"],
        }

        return permissions_map.get(role, ["clients"])
