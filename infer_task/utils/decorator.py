import sys
from functools import wraps

def try_hold_placement_group(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        _, is_placed = self.check_and_hold_placement_group()
        if is_placed:
            result = func(self, *args, **kwargs)
        else:
            print("Unable get enough resources", file=sys.stderr)
            return False
        return result
    return wrapper

def release_placement_group(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        result = func(self, *args, **kwargs)
        self.release_placemen_group()
        return result
    return wrapper