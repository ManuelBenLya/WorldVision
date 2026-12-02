"""Shared HTTP client with retries and exponential backoff."""

import threading

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "worldvision-data-pipeline/0.1"

_local = threading.local()


def build_session() -> requests.Session:
    retry = Retry(
        total=5,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "HEAD"),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=32)
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def thread_session() -> requests.Session:
    """One session per thread: requests.Session is not guaranteed to be thread-safe."""
    session = getattr(_local, "session", None)
    if session is None:
        session = build_session()
        _local.session = session
    return session
