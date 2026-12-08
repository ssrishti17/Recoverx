import os

# The general suite fires many requests from one client; rate limiting has its
# own dedicated tests (tests/test_phase16_ratelimit.py) that switch it back on.
os.environ.setdefault("RECOVERX_RATE_LIMIT_DISABLED", "1")
