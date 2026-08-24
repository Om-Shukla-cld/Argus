import time
from typing import Optional

import redis

from app.config import settings

redis_client = redis.Redis(
    host=settings.redis_host, port=settings.redis_port, db=settings.redis_db,
    decode_responses=True,
)


def check_velocity(user_id: str) -> Optional[str]:
    """
    Sliding-window style counter: how many transactions has this user
    made in the last `velocity_window_seconds`. Cheap O(1) Redis ops
    so this can run synchronously inside the request path.
    """
    key = f"velocity:{user_id}"
    count = redis_client.incr(key)
    if count == 1:
        redis_client.expire(key, settings.velocity_window_seconds)

    if count > settings.velocity_max_txns:
        return "HIGH_VELOCITY"
    return None


def check_geo_jump(user_id: str, location: str) -> Optional[str]:
    """
    Compares the current transaction location against the last known
    location + timestamp. If the user "moved" too fast, flag it.
    Stored as a simple string "location|timestamp" in Redis.
    """
    key = f"lastloc:{user_id}"
    prev = redis_client.get(key)
    now = time.time()

    flag = None
    if prev:
        prev_location, prev_ts = prev.rsplit("|", 1)
        prev_ts = float(prev_ts)
        elapsed_minutes = max((now - prev_ts) / 60, 0.01)

        if prev_location != location and elapsed_minutes < 10:
            flag = "IMPOSSIBLE_TRAVEL"

    redis_client.set(key, f"{location}|{now}", ex=60 * 60 * 24)
    return flag


def record_amount(user_id: str, amount: float) -> None:
    """Keep a rolling list (capped) of recent amounts for spike detection."""
    key = f"amounts:{user_id}"
    redis_client.lpush(key, amount)
    redis_client.ltrim(key, 0, 19)  # keep last 20
    redis_client.expire(key, 60 * 60 * 24 * 7)


def get_recent_avg_amount(user_id: str) -> float:
    key = f"amounts:{user_id}"
    values = redis_client.lrange(key, 0, -1)
    if not values:
        return 0.0
    nums = [float(v) for v in values]
    return sum(nums) / len(nums)
