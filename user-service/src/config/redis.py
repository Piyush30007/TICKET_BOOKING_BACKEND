import asyncio
from typing import Optional

import redis.asyncio as aioredis
from redis.backoff import ExponentialBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from src.config.logger import get_logger
from src.config.settings import get_settings

logger = get_logger("redis")


class RedisClient:
    """Singleton wrapper around an async Redis client with a bounded retry strategy."""

    _instance: Optional["RedisClient"] = None #hold the single redis client object one it is created until then it is none 
    _lock: Optional[asyncio.Lock] = None #this is used to prevent the race condition when multiple threads are trying to create the redis client at the same time 
    _allow_init: bool = False #this is used to prevent the direct instantiation of the redis client since python deosnt have private members so we use this flag to prevent the direct instantiation  

    def __init__(self) -> None: #this is the constructor of the class and it is called only once when the redis client is created 
        if not RedisClient._allow_init:
            raise RuntimeError(
                "Direct instantiation of RedisClient is not allowed. "
                "Use 'await RedisClient.get_instance()' instead."
            ) #if someone tries to create the redis client directly then it will raise a runtime error 
            
        self._client: Optional[aioredis.Redis] = None #hold the redis client object 

    @classmethod
    def _get_lock(cls) -> asyncio.Lock: #this is a class method and it is used to get the lock 
        """Return an asyncio.Lock bound to the current running event loop."""
        if cls._lock is None: 
            cls._lock = asyncio.Lock()
        return cls._lock

    @classmethod
    async def get_instance(cls) -> aioredis.Redis: # if someone need redis service in user-service then they can use this method to get the redis client instance 
        """Return the shared Redis client instance, connecting with retries if needed."""
        if cls._instance is not None and cls._instance._client is not None: #if the redis client is already created then return it 
            return cls._instance._client

        async with cls._get_lock(): #if the redis client is not created then create it and return it 
            # double check to prevent the race condition 
            if cls._instance is not None and cls._instance._client is not None:
                return cls._instance._client
            # allow the instantiation of the class
            cls._allow_init = True
            try:
                instance = cls() #create the instance of the class
            finally:
                cls._allow_init = False
            # connect to redis with retry strategy
            instance._client = await cls._connect_with_retry() #connect to redis with retry strategy
            cls._instance = instance #store the instance of the class 
            return cls._instance._client #return the instance of the class

    @classmethod 
    async def _connect_with_retry(cls) -> aioredis.Redis: #this is a class method and it is used to connect to redis with retry strategy 
        """Establish a Redis connection using a bounded retry strategy."""
        settings = get_settings() #get the settings from the environment variables 
        max_retries = max(1, settings.redis_max_retries) #get the max retries from the environment variables and ensure it is at least 1 
        retry_delay = max(0.0, settings.redis_retry_delay) #get the retry delay from the environment variables and ensure it is at least 0.0 
        #create the retry policy
        retry_policy = Retry( #create the retry policy
            backoff=ExponentialBackoff(cap=max(retry_delay * 4, 1.0), base=max(retry_delay, 0.1)), #create the exponential backoff 
            retries=max_retries, #set the max retries 
        )

        last_error: Optional[Exception] = None
        #retry loop for connecting to redis
        for attempt in range(1, max_retries + 1): #loop for max retries 
            client = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=settings.redis_socket_timeout,
                socket_timeout=settings.redis_socket_timeout,
                retry=retry_policy,
                retry_on_timeout=True,
            )
            try:
                await client.ping()
                logger.info(
                    "Connected to Redis successfully",
                    extra={"extra_data": {"attempt": attempt, "max_retries": max_retries}},
                )
                return client
            except (RedisError, OSError, TimeoutError) as exc:
                last_error = exc
                await client.aclose()
                logger.warning(
                    f"Redis connection attempt {attempt}/{max_retries} failed: {exc}",
                    extra={"extra_data": {"attempt": attempt, "max_retries": max_retries}},
                ) 
                if attempt < max_retries and retry_delay > 0:
                    await asyncio.sleep(retry_delay)

        logger.error(
            f"Failed to connect to Redis after {max_retries} attempts",
            exc_info=last_error,
        )
        raise ConnectionError(
            f"Could not connect to Redis after {max_retries} attempts: {last_error}"
        ) from last_error

    @classmethod
    async def close(cls) -> None: #this is a class method and it is used to close the redis connection 
        """Close the active Redis connection and reset the singleton instance."""
        if cls._instance is not None and cls._instance._client is not None: #if the redis client is already created then close it 
            await cls._instance._client.aclose() #close the redis connection 
            cls._instance._client = None #set the redis client to None 
            logger.info("Redis connection closed cleanly.") #log the redis connection closed cleanly 
        cls._instance = None
        cls._lock = None
