import asyncio
from collections.abc import AsyncGenerator
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from src.config.logger import get_logger
from src.config.settings import get_settings

logger = get_logger("database")


class Base(AsyncAttrs, DeclarativeBase):
    """Base declarative class for all SQLAlchemy ORM models."""

    pass


class DatabaseClient:
    """Singleton wrapper around SQLAlchemy AsyncEngine and async_sessionmaker."""
    #singleton pattern
    _instance: Optional["DatabaseClient"] = None
    _lock: Optional[asyncio.Lock] = None
    _allow_init: bool = False

    def __init__(self) -> None:
        if not DatabaseClient._allow_init:
            raise RuntimeError(
                "Direct instantiation of DatabaseClient is not allowed. "
                "Use 'await DatabaseClient.get_instance()' instead."
            )
        self._engine: Optional[AsyncEngine] = None
        self._session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    @property
    def engine(self) -> AsyncEngine: # this is a getter method for the engine 
        """Return the active AsyncEngine."""
        if self._engine is None: #if the engine is not initialized then raise an error 
            raise RuntimeError("Database engine is not initialized.") #raise an error 
        return self._engine #return the engine 

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]: # this is a getter method for the session factory
        """Return the active async_sessionmaker."""
        if self._session_factory is None: #if the session factory is not initialized then raise an error 
            raise RuntimeError("Database session factory is not initialized.") #raise an error 
        return self._session_factory #return the session factory 

    @classmethod
    def _get_lock(cls) -> asyncio.Lock: # this is a class method and it is used to get the lock 
        """Return an asyncio.Lock for thread/coroutine-safe initialization."""
        if cls._lock is None: #if the lock is not initialized then create it 
            cls._lock = asyncio.Lock() #create the lock 
        return cls._lock #return the lock 

    @classmethod
    async def get_instance(cls) -> "DatabaseClient": # this is a class method and it is used to get the instance of the DatabaseClient
        """Return the shared DatabaseClient singleton, connecting with retries if needed."""
        if cls._instance is not None and cls._instance._engine is not None: #if the instance is already initialized then return it 
            return cls._instance #return the instance 

        async with cls._get_lock(): #use the lock to ensure that the instance is initialized only once 
            if cls._instance is not None and cls._instance._engine is not None:
                return cls._instance

            cls._allow_init = True
            try:
                instance = cls()
            finally:
                cls._allow_init = False

            engine = await cls._connect_with_retry()
            instance._engine = engine
            instance._session_factory = async_sessionmaker(
                bind=engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False,
            )
            cls._instance = instance
            return cls._instance

    @classmethod
    async def _connect_with_retry(cls) -> AsyncEngine: # this is a class method and it is used to create the engine with retry 
        """Create the AsyncEngine and verify PostgreSQL connectivity with bounded retries."""
        settings = get_settings() #get the settings 
        max_retries = max(1, settings.db_max_retries) #get the max retries 
        retry_delay = max(0.0, settings.db_retry_delay) #get the retry delay 
        last_error: Optional[Exception] = None #initialize the last error to None 

        for attempt in range(1, max_retries + 1): #loop for the retries 
            engine = create_async_engine(
                settings.database_url, #set the database url 
                pool_size=settings.db_pool_size, #set the pool size 
                max_overflow=settings.db_max_overflow, #set the max overflow 
                pool_pre_ping=True, #set the pool pre ping 
                echo=settings.db_echo, #set the echo 
            )
            try:
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                logger.info(
                    "Connected to PostgreSQL successfully",
                    extra={"extra_data": {"attempt": attempt, "max_retries": max_retries}},
                )
                return engine
            except (SQLAlchemyError, OSError, TimeoutError) as exc:
                last_error = exc
                await engine.dispose()
                logger.warning(
                    f"PostgreSQL connection attempt {attempt}/{max_retries} failed: {exc}",
                    extra={"extra_data": {"attempt": attempt, "max_retries": max_retries}},
                )
                if attempt < max_retries and retry_delay > 0:
                    await asyncio.sleep(retry_delay)

        logger.error(
            f"Failed to connect to PostgreSQL after {max_retries} attempts",
            exc_info=last_error,
        )
        raise ConnectionError(
            f"Could not connect to PostgreSQL after {max_retries} attempts: {last_error}"
        ) from last_error

    @classmethod
    async def close(cls) -> None: # this is a class method and it is used to close the engine connection pool 
        """Dispose of the engine connection pool and reset the singleton."""
        if cls._instance is not None and cls._instance._engine is not None: #if the instance is already initialized then close it 
            await cls._instance._engine.dispose() #close the engine connection pool 
            cls._instance._engine = None #set the engine to None 
            cls._instance._session_factory = None #set the session factory to None
            logger.info("PostgreSQL connection pool closed cleanly.")
        cls._instance = None #set the instance to None 
        cls._lock = None #set the lock to None 


async def get_db() -> AsyncGenerator[AsyncSession, None]: # this is a class method and it is used to get the session from the session factory 
    """FastAPI dependency yielding a per-request AsyncSession from the shared pool."""
    db = await DatabaseClient.get_instance() #get the instance of the DatabaseClient 
    async with db.session_factory() as session: #get the session from the session factory 
        try: 
            yield session #yield the session 
            await session.commit() #commit the session 
        except Exception: #if there is an exception
            await session.rollback() #rollback the session 
            raise #raise the exception 
            await session.rollback()
            raise
