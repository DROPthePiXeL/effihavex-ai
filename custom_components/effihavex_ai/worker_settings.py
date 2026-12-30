"""Validate explicit observer connections locally without reading files or connecting."""

from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from .const import (
    CONF_WORKER_TLS_CA, CONF_WORKER_TLS_CERT, CONF_WORKER_TLS_KEY, CONF_WORKER_TOKEN, CONF_WORKER_URL,
)
from .worker_client import RemoteWorkerTLS, WorkerClient

TLS_FIELDS = (CONF_WORKER_TLS_CA, CONF_WORKER_TLS_CERT, CONF_WORKER_TLS_KEY)


def trial_client(options: object) -> tuple[WorkerClient, bool]:
    """Only direct loopback HTTP or private HTTPS with a dedicated client identity."""
    if not isinstance(options, Mapping):
        raise ValueError
    endpoint, token = options.get(CONF_WORKER_URL), options.get(CONF_WORKER_TOKEN)
    if not isinstance(endpoint, str) or not isinstance(token, str) or any(c.isspace() for c in endpoint):
        raise ValueError
    paths = [options.get(key, "") for key in TLS_FIELDS]
    if not all(isinstance(p, str) and "\x00" not in p for p in paths):
        raise ValueError
    remote = urlsplit(endpoint).scheme == "https"
    if remote:
        if not all(Path(p).is_absolute() for p in paths) or len(set(paths)) != 3:
            raise ValueError
    elif any(paths):
        raise ValueError
    tls = RemoteWorkerTLS(*paths) if remote else None
    return WorkerClient(endpoint, token, remote_tls=tls), remote
