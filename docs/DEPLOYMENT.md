# Development packaging

## Native Home Assistant integration

Run `python -B tools/package_dev.py` from the project root. Run
`python -B -m tools.check_packages` to verify every archive against source
and the generated `SHA256SUMS` file. Copy the native
archive's `custom_components/effihavex_ai` folder to the configuration
directory of an isolated Home Assistant test instance, then restart Core.
For an update, back up Core, replace the existing integration folder with
the versioned folder from the archive and keep the configuration entry.
The archive contains the native module, English and Polish translations,
the panel assets and the shared domain library. The [quick start](../README.md)
explains setup.

From Home Assistant 2026.11, the native Marketplace supersedes the HACS
integration. The generated private Marketplace layout has `hacs.json` and
exactly one integration. The compute app has its own separate layout.
Marketplace installation requires owner-approved publication in a public
GitHub repository with complete project metadata. The archive installation is
the distribution path for private development validated on the 2026.12.2
Core test harness. The legacy `hacs.json` layout remains compatible in
structure, with legacy installation outside the tested Core range.
[Marketplace](https://www.home-assistant.io/integrations/marketplace/) · [Repository layout](https://contributors.home-assistant.io/marketplace/reference/repository-structure/)

## Standalone worker

Build the standalone OCI image using the generated
`effihavex-worker-0.4.5-standalone-lan-source.zip` context or the workspace root with
`docker build -t effihavex-worker:0.4.5-cpu-slim .`. The image runs as UID 65532
and binds its own loopback by default. For an explicitly configured
private development deployment, mount a token file readable by that UID
as `/run/secrets/worker.token`. Set `EHX_WORKER_TOKEN_FILE` to that path.
Mount a dedicated certificate chain and key read-only and use
`--bind 0.0.0.0 --certfile /run/secrets/worker-cert.pem --keyfile /run/secrets/worker-key.pem --same-host-peer <Core-IP>`.
Use an isolated same-host network. `<Core-IP>` is the one literal private
IPv4 address allowed to reach the local TLS listener. The Tier A client supports
loopback HTTP and TLS endpoints addressed by private IPv4. The certificate
must identify the worker's selected IP address and chain to a trusted CA.

Example on a single development host, starting the worker without Docker.
The secret file must contain 32–256 visible ASCII characters with an
optional trailing newline.

```powershell
$env:EHX_WORKER_TOKEN_FILE = Join-Path $PWD 'worker.token'
python -m ehx_worker
```

The worker serves authenticated health, heartbeat, version negotiation,
series statistics and baseline forecasts. The HA integration runs
independently of the worker. Its Tier A development client is callable
from Python. `python -m ehx_worker --version` reports engine and wire versions
offline. The default log level reports the same versions when the listener
is ready. The authenticated API reports the engine version when available.

The native Forecasts view can run a bounded local baseline on Recorder
data without pairing a worker. For a worker forecast job, create a
`BaselineForecastInput` from the
typed shared contracts in `ehx_core/forecast_wire.py`. Call
`WorkerClient.submit_baseline_forecast` with callbacks for the current
configuration and input revisions, then poll the returned ticket. The
client binds the returned signal, issue timestamp, time grid and revisions
to the submitted context. Persist a successful forecast with
`store.record_forecast(report.result, available_at=report.received_at)`.
Receipt time comes from the client after validation. The forecast worker
accepts up to 768 source observations, 288 UTC grid points, and a horizon
within seven days of issue. Native Home Assistant configuration of this
worker capability remains open.

## Explicit LAN mutual TLS

Configure a different LAN worker through the Python client with
`RemoteWorkerTLS(ca_file, certificate_file, key_file)`. Use a private
IPv4 endpoint and a server certificate with that address in its SAN.
The worker CLI requires both server PEM files, a dedicated
`--client-ca-file`, and the verified client's
`--client-cert-sha256` leaf fingerprint in hex. The bearer token
also remains required. Keep CA, private-key and token files outside
the source tree and use separate credentials for worker service access.
[Python TLS verification](https://docs.python.org/3/library/ssl.html) · [OpenSSL verification options](https://docs.openssl.org/master/man1/openssl-verification-options/)

Tier A starts the outbound connection. Use
`WorkerClient.submit_dataset_summary` and a typed `DatasetSnapshot`
with one approved numeric feature. Use a separate local key for dataset
pseudonymization. The remote schema carries approved feature labels and
numeric data, with an opaque snapshot ID. Raw series and forecasts
remain local capabilities.

## Optional inference environments

Choose one inference requirements file per development environment.
CPU JSON inference works with the standard library.

| File | Runtime |
|---|---|
| `requirements-inference-cpu.txt` | ONNX Runtime CPU |
| `requirements-inference-openvino.txt` | OpenVINO for compatible Intel GPU drivers |
| `requirements-inference-cuda.txt` | ONNX Runtime CUDA provider. Compatible CUDA and cuDNN are provisioned separately. |

For a synthetic comparison, install the chosen runtime and `onnx` in
that environment, then run `python -m tools.benchmark_inference --backend cpu`
or explicitly choose `intel` or `cuda`. Observe driver prerequisites and
allowlisted model approval. Container GPU exposure belongs on a supported
standalone or remote host, with the specific device exposed to the
container. GPU packages remain outside the CPU worker archive.
[OpenVINO requirements](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html) · [CUDA provider prerequisites](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) · [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

## Home Assistant OS compute app

Build the archives, then extract the `effihavex_engine` directory from
the app archive under the isolated Supervisor instance's local apps
directory. Reload the local app list. The local app reads its dedicated
token file from its own app configuration directory. See the
[app instructions](../deploy/home-assistant/effihavex_engine/DOCS.md).
The app's default loopback runs inside its container. Same-host private
TLS requires the exact Core peer address. The CPU privilege audit checks
that defined API grants, host networking, device passthrough and broad mounts
stay restricted. [Home Assistant app configuration](https://contributors.home-assistant.io/apps/reference/configuration/)

Image build, Supervisor installation and reference hardware validation
are pending. The [manual validation checklist](development/MANUAL_APP_VALIDATION.md)
defines the next checks. [Release process](development/RELEASE_PROCESS.md)
lists generated metadata and supported wire versions.
