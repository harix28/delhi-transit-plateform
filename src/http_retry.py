"""Interpret provider Retry-After headers without retrying early."""
import math
from datetime import timezone
from email.utils import parsedate_to_datetime


def retry_delay(value, now):
    try:
        delay = float(value)
        if math.isfinite(delay):
            return max(1, delay)
    except (ValueError, TypeError):
        pass
    try:
        stamp = parsedate_to_datetime(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(1, stamp.timestamp() - now)
    except (ValueError, TypeError, OverflowError):
        return 5
