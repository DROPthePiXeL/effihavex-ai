"""Run the EffiHavex development compute worker."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import ssl

from custom_components.effihavex_ai.ehx_core.compute_capability import detect_compute_capabilities

from . import ENGINE_VERSION
from .http import WorkerServer
from .protocol import API_VERSION, SCHEMA_VERSION, validate_token
from .scheduler import Scheduler


def _load_token() -> str:
    token = os.environ.get("EHX_WORKER_TOKEN")
    filename = os.environ.get("EHX_WORKER_TOKEN_FILE")
    if filename is not None and token is None:
        with open(filename, encoding="ascii") as token_file:
            token = token_file.read(259).removesuffix("\n")
    elif token is None or filename is not None:
        raise ValueError("Configure exactly one of EHX_WORKER_TOKEN and EHX_WORKER_TOKEN_FILE.")
    validate_token(token)
    return token


def _stop(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _tls_context(args: argparse.Namespace) -> ssl.SSLContext | None:
    remote = args.client_ca_file is not None or args.client_cert_sha256 is not None
    if remote and not (args.client_ca_file and args.client_cert_sha256):
        raise ValueError("Remote mode requires both a client CA file and a client certificate fingerprint.")
    if not remote and args.certfile is None and args.keyfile is None:
        return None
    if not args.certfile or not args.keyfile:
        raise ValueError("TLS requires both a certificate file and a key file.")
    tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
    tls_context.load_cert_chain(args.certfile, args.keyfile, password="")
    if remote:
        tls_context.load_verify_locations(cafile=args.client_ca_file)
        tls_context.verify_mode = ssl.CERT_REQUIRED
    return tls_context


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    version = f"EffiHavex AI Engine {ENGINE_VERSION} (API {API_VERSION}, wire schema {SCHEMA_VERSION})"
    parser.add_argument("--version", action="version", version=version)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    parser.add_argument("--bind", default="127.0.0.1", help="Numeric IPv4 address")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--certfile", help="TLS certificate chain in PEM format")
    parser.add_argument("--keyfile", help="TLS private key in PEM format")
    parser.add_argument("--client-ca-file", help="Remote mode requires a dedicated client CA in PEM format")
    parser.add_argument("--client-cert-sha256", help="Remote client leaf certificate SHA-256, 64 hex digits")
    parser.add_argument("--same-host-peer", help="One literal RFC1918 client IPv4 for non-loopback local TLS")
    parser.add_argument("--queue-capacity", type=int, default=8)
    parser.add_argument("--history-capacity", type=int, default=128)
    parser.add_argument("--worker-count", type=int, default=1, help="Concurrent jobs within detected capacity")
    args = parser.parse_args()
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(message)s")
    scheduler: Scheduler | None = None
    try:
        token = _load_token()
        tls_context = _tls_context(args)
        capabilities = detect_compute_capabilities()
        available_workers = capabilities.compute_thread_budget
        if not 1 <= args.worker_count <= available_workers:
            raise ValueError(f"Worker count must be between 1 and {available_workers} on this host.")
        scheduler = Scheduler(
            queue_capacity=args.queue_capacity, history_capacity=args.history_capacity, worker_count=args.worker_count,
        )
        with WorkerServer(
            scheduler, token, bind=args.bind, port=args.port, tls_context=tls_context,
            client_cert_sha256=args.client_cert_sha256, same_host_peer=args.same_host_peer,
            compute_capabilities=capabilities,
        ) as server:
            logging.info("%s is ready.", version)
            previous = signal.signal(signal.SIGTERM, _stop)
            try:
                server.serve_forever()
            finally:
                signal.signal(signal.SIGTERM, previous)
    except KeyboardInterrupt:
        return
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    except OSError:
        parser.exit(2, "Cannot start the worker listener or read a configured secret.\n")
    finally:
        if scheduler is not None:
            scheduler.close()


if __name__ == "__main__":
    main()
