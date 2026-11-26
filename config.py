"""Configuration for the Seeking Alpha Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                  port the API listens on (default 8000)
    SEEKING_ALPHA_PROXY   a rotating datacenter proxy URL, e.g. http://user:pass@host:port
                          (default: none, requests go out from your own connection).
                          Seeking Alpha answers one connection about 15 new calls, then refuses
                          it for 15 minutes or more. A few calls work without a proxy; for real
                          use set a rotating datacenter proxy, and every session of 10 calls
                          leaves from a fresh address.

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

SEEKING_ALPHA_PROXY = os.environ.get("SEEKING_ALPHA_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
MAX_RETRIES = 3
RETRY_BACKOFF = 2
SEEKING_ALPHA_EXIT = SEEKING_ALPHA_PROXY      # the exit every session leaves through: your proxy, or direct
SEEKING_ALPHA_FALLBACK_EXITS = ()            # every try leaves through SEEKING_ALPHA_PROXY, each on a new session
SEEKING_ALPHA_IMPERSONATE = 'chrome131_android'
SEEKING_ALPHA_RETRY_BACKOFF = 0.3
SEEKING_ALPHA_SESSION_CALLS = 10             # calls one session serves; then a new session (a fresh address on a rotating proxy)
SEEKING_ALPHA_TRANSCRIPT_AUDIO = False
SEEKING_ALPHA_TRIES = 4
SEEKING_ALPHA_WORKERS = 6
