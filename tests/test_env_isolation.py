"""The .env a process reads is the checkout's own, and pytest can never publish.

Regression for 2026-12-21: pytest in a git worktree (``.claude/worktrees/<name>/``,
which has no ``.env`` of its own) made a live request to the X API, because a bare
``load_dotenv()`` searches upward and found the main checkout's ``.env`` with
``POST_TWEET=true`` and real credentials.
"""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import requests

import src.config

REPO = Path(src.config.__file__).resolve().parent.parent


@pytest.fixture
def _reload_config_after():
    yield
    importlib.reload(src.config)


def test_config_loads_only_the_checkouts_own_dotenv(monkeypatch, _reload_config_after):
    calls = []
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: calls.append((a, k)) or False)
    cfg = importlib.reload(src.config)
    assert calls == [((cfg.PROJECT_ROOT / ".env",), {})]


def test_a_worktree_without_a_dotenv_does_not_inherit_its_parents(tmp_path):
    """Rebuild the worktree layout: a parent directory holding a .env, a checkout
    below it without one. Import config from the child in a clean subprocess; the
    parent's POST_TWEET=true must not reach it."""
    parent = tmp_path / "parent"
    child = parent / "worktree"
    child.mkdir(parents=True)
    (parent / ".env").write_text("POST_TWEET=true\nX_API_KEY=leaked-from-parent\n")
    for name in ("src", "config"):
        (child / name).symlink_to(REPO / name, target_is_directory=True)

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "PYTHONPATH": str(child),
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import src.config as c; print(c.POST_TWEET, repr(c.X_API_KEY), c.PROJECT_ROOT)",
        ],
        cwd=child,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    post_tweet, api_key, project_root = proc.stdout.split()
    assert Path(project_root) == child
    assert post_tweet == "False"
    assert api_key == "''"


def test_pytest_pins_publishing_off():
    assert os.environ["POST_TWEET"] == "false"
    assert src.config.POST_TWEET is False
    assert src.config.POST_INVESTOR_LETTER is False
    assert src.config.X_API_KEY == ""


def test_default_publisher_cannot_post_from_a_test():
    """Even post_enabled=True with config-default credentials never leaves the process."""
    from src.social.twitter import TwitterPublisher

    result = TwitterPublisher(post_enabled=True).publish("hello", run_id="t")
    assert result.status == "missing_credentials"


@pytest.mark.parametrize(
    "url",
    [
        "https://api.twitter.com/2/tweets",
        "https://upload.twitter.com/1.1/media/upload.json",
        "https://api.x.com/2/tweets",
        "https://x.com/",
    ],
)
def test_pytest_cannot_reach_x(url):
    with pytest.raises(RuntimeError, match="tried to reach X"):
        requests.Session().post(url, json={"text": "hi"}, timeout=1)
