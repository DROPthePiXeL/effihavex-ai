"""Entrypoint for the Home Assistant OS development app."""

import json
import os
from pathlib import Path
import sys


def main() -> None:
    config = Path("/config")
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    command = [
        sys.executable, "-B", "-m", "ehx_worker",
        "--worker-count", str(options.get("workers", 1)),
        "--log-level", options.get("log_level", "INFO"),
    ]
    if options["enable_private_tls"] is True:
        command.extend([
            "--bind", "0.0.0.0", "--certfile", str(config / "worker-cert.pem"),
            "--keyfile", str(config / "worker-key.pem"),
            "--same-host-peer", options.get("same_host_peer", ""),
        ])
    safe_env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR")
        if key in os.environ
    }
    safe_env.update({
        "EHX_WORKER_TOKEN_FILE": str(config / "worker.token"),
        "PYTHONUNBUFFERED": "1",
    })
    os.execve(sys.executable, command, safe_env)


if __name__ == "__main__":
    main()
