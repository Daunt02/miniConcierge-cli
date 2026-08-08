import time
from functools import wraps

def auto_retry(max_retries: int = 3, delay: float = 1.0, exceptions=(Exception,)):
    """Decorator to retry transient hardware or IO failures with exponential backoff."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            current_delay = delay
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    if attempt == max_retries:
                        raise e
                    time.sleep(current_delay)
                    current_delay *= 2.0
        return wrapper
    return decorator
