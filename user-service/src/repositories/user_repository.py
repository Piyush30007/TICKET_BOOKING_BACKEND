from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.user import User


class UserRepository:
    """Data-access repository for User ORM operations."""

    @staticmethod
    async def get_by_email(session: AsyncSession, email: str) -> Optional[User]:
        """Fetch a user record by normalized email address."""
        stmt = select(User).where(User.email == email.strip().lower())
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_id(session: AsyncSession, user_id: str) -> Optional[User]:
        """Fetch a user record by primary key ID."""
        stmt = select(User).where(User.id == user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def create_user(
        session: AsyncSession,
        *,
        first_name: str,
        last_name: str,
        email: str,
        password_hash: Optional[str] = None,
        email_verified: bool = False,
    ) -> User:
        """Persist a new User record and flush to assign defaults."""
        user = User(
            first_name=first_name,
            last_name=last_name,
            email=email.strip().lower(),
            password_hash=password_hash,
            email_verified=email_verified,
        )
        session.add(user)
        await session.flush()
        await session.refresh(user)
        return user
