"""Provision a single dedicated private PC worker and HA client. No network discovery."""

from __future__ import annotations

import argparse
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile

_PRIVATE = tuple(IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _ip(value: str) -> str:
    ip = IPv4Address(value)
    if str(ip) != "127.0.0.1" and not any(ip in block for block in _PRIVATE):
        raise ValueError("Expected 127.0.0.1 or a private RFC1918 IPv4 address")
    return str(ip)


def _openssl(*args: str) -> None:
    executable = shutil.which("openssl")
    if not executable:
        raise RuntimeError("OpenSSL CLI is required to issue the certificates")
    subprocess.run(
        [executable, *args], check=True, timeout=20, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def provision(directory: Path, worker_ip: str) -> None:
    """Issue a fresh pair, expire after 90 days. Keep each trust direction separate."""
    worker_ip = _ip(worker_ip)
    directory = directory.absolute()
    if directory.exists() or directory.is_symlink():
        raise FileExistsError("Use a new private directory")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".ehx-") as tmp:
        work = Path(tmp)
        stage = work / "bundle"
        pc, core = stage / "pc", stage / "core"
        for folder in (stage, pc, core):
            folder.mkdir(mode=0o700)
        key_args = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes")
        for role, target, peer, usage in (
            ("worker", pc, core, "serverAuth"), ("client", core, pc, "clientAuth"),
        ):
            issuer = peer / "ca.pem"
            ca_key = work / f"{role}-ca.key"
            request = work / f"{role}.csr"
            config = work / f"{role}.cnf"
            key, cert = target / f"{role}.key", target / f"{role}.pem"
            _openssl(
                "req", "-x509", *key_args, "-days", "91", "-subj", f"/CN=EffiHavex {role} CA",
                "-keyout", str(ca_key), "-out", str(issuer),
                "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            )
            _openssl(
                "req", "-new", *key_args, "-subj", f"/CN=EffiHavex {role}",
                "-keyout", str(key), "-out", str(request),
            )
            key.chmod(0o600)
            config.write_text(
                "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                f"extendedKeyUsage={usage}\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
                + (f"subjectAltName=IP:{worker_ip}\n" if role == "worker" else ""), encoding="ascii",
            )
            _openssl(
                "x509", "-req", "-in", str(request), "-CA", str(issuer), "-CAkey", str(ca_key),
                "-set_serial", "0x" + secrets.token_hex(16), "-days", "90",
                "-extfile", str(config), "-out", str(cert),
            )
            _openssl("verify", "-CAfile", str(issuer), "-purpose",
                     "sslserver" if role == "worker" else "sslclient", str(cert))
        pin = sha256(ssl.PEM_cert_to_DER_cert((core / "client.pem").read_text(encoding="ascii"))).hexdigest()
        (pc / "peer.json").write_text(json.dumps({"ip": worker_ip, "client_pin": pin}), encoding="ascii")
        token = secrets.token_urlsafe(48)
        for folder in (pc, core):
            target = folder / "worker.token"
            target.write_text(token + "\n", encoding="ascii")
            target.chmod(0o600)
        stage.rename(directory)


def serve(folder: Path) -> None:
    """Run in the foreground with restricted dataset scope, never auto-start."""
    folder = folder.resolve(strict=True)
    peer = json.loads((folder / "peer.json").read_bytes())
    root = Path(__file__).resolve().parent
    if not (root / "ehx_worker" / "__main__.py").is_file():
        raise ValueError("Run serve from the extracted PC worker distribution")
    environment = {k: os.environ[k] for k in (
        "PATH", "HOME", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL",
    ) if k in os.environ}
    environment["EHX_WORKER_TOKEN_FILE"] = str(folder / "worker.token")
    # Windows execve drops quoting around a Python path with spaces and the -c
    # argument. Re-enter the script with an argv list, then run in this process.
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "serve", "--pc", str(folder)]
        if os.name != "nt":
            os.execve(sys.executable, command, environment)
        try:
            raise SystemExit(subprocess.run(command, env=environment).returncode)
        except KeyboardInterrupt:
            raise SystemExit(130) from None
    os.chdir(root)
    os.environ.clear()
    os.environ.update(environment)
    sys.path.insert(0, str(root))
    sys.argv = [
        "ehx_worker",
        "--bind", _ip(peer["ip"]), "--port", "8765", "--worker-count", "1",
        "--certfile", str(folder / "worker.pem"), "--keyfile", str(folder / "worker.key"),
        "--client-ca-file", str(folder / "ca.pem"), "--client-cert-sha256", peer["client_pin"],
    ]
    runpy.run_module("ehx_worker", run_name="__main__")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pair = commands.add_parser("pair", help="Create certificates and token, no listener")
    pair.add_argument("--worker-ip", required=True)
    pair.add_argument("--output", required=True, type=Path)
    start = commands.add_parser("serve", help="Start one foreground PC worker, TCP 8765")
    start.add_argument("--pc", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "pair":
        provision(args.output, args.worker_ip)
        print("Created private pc and core directories. No service started.")
    else:
        serve(args.pc)
