"""Session-wide guard rails: a test can never publish to X.

Two invariants, enforced however the suite is invoked (CI, the main checkout with
its real ``.env``, or a worktree):

1. **Publishing is off.** ``POST_TWEET`` and ``POST_INVESTOR_LETTER`` are pinned to
   ``false`` *before* ``src.config`` is imported, as explicit values rather than
   unset ones: ``load_dotenv`` only skips variables already present in the
   environment (docs/incidents.md, 2026-07-06 and 2026-12-21). The X credentials
   are blanked for the same reason, so a publisher built from config defaults
   reports ``missing_credentials`` instead of reaching the network.
2. **X is unreachable.** ``requests.Session.request`` refuses any URL on an X host,
   so a test that somehow gets past (1) fails loudly instead of posting. Publisher
   tests pass their own fake sessions and never meet this.
"""

import os
import urllib.parse

import requests

os.environ["POST_TWEET"] = "false"
os.environ["POST_INVESTOR_LETTER"] = "false"
for _key in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"):
    os.environ[_key] = ""

_X_HOST_SUFFIXES = (".twitter.com", ".x.com")
_real_request = requests.Session.request


def _refuse_x(self, method, url, *args, **kwargs):
    host = urllib.parse.urlsplit(str(url)).hostname or ""
    if host in {"twitter.com", "x.com"} or host.endswith(_X_HOST_SUFFIXES):
        raise RuntimeError(
            f"pytest tried to reach X ({method} {url}). Publishing must be stubbed in "
            "tests; see tests/conftest.py."
        )
    return _real_request(self, method, url, *args, **kwargs)


requests.Session.request = _refuse_x
