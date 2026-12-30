# Intel N100 Validation Procedure (168-Hour Reproducible Workflow)

> [!IMPORTANT]
> This protocol has **not** yet been executed on an Intel N100 host. All measurements captured during development on Windows 11 (`Intel Core i9-13980HX`) are **development smoke metrics only** and must **not** be reported as Intel N100 qualification.

## Target Reference Host
- CPU: Intel Processor N100 (4 cores / 4 threads)
- RAM: 12 GB shared
- OS: Home Assistant OS (HA OS), containerised Supervisor environment
- Co-resident workloads: Home Assistant Core, MQTT, ESPHome, Frigate (multi-camera), Recorder SQLite/MariaDB

## 168-Hour Monitoring Workflow (`tools/n100_soak_monitor.py`)
1. **Start lightweight 1-minute sampling (10,080 samples = 7 days)**:
   ```bash
   python3 -B -m tools.n100_soak_monitor sample \
     --out /tmp/ehx_n100_soak.jsonl \
     --db /config/.storage/effihavex_ai-<entry_id>.sqlite3 \
     --count 10080 --interval-s 60
   ```
2. **Collect Home Assistant diagnostics**: Download the entry diagnostics JSON from HA UI (`Settings -> Devices & Services -> EffiHavex AI -> Download diagnostics`). `diagnostics.py` automatically runs `sanitize_diagnostic_report()` to redact tokens, keys, certificates, URL credentials, and coordinates, and exports `telemetry_counters` (`reloads`, `failed_requests`, `pressure_events`, `data_quality_events`, `forecast_timing`, `worker_timing`) and `storage_sizes`.
3. **Export sanitized summary**:
   ```bash
   python3 -B -m tools.n100_soak_monitor summarize \
     --input /tmp/ehx_n100_soak.jsonl \
     --out /tmp/ehx_n100_summary.json
   ```
4. **Verify acceptance targets**:
   - Idle CPU average `< 2%`, Tier A RSS `< 128 MB`, Tier B RSS `< 256 MB`
   - Zero unbounded DB/WAL growth across 168 h
   - Adaptive resource profile defers optional computation under simulated Frigate spikes (`pressure_events > 0`) and recovers smoothly
   - Worker outage opens `WorkerBridge` circuit breaker cleanly with Tier A fallback and zero HA event-loop blocking warnings
   - `physical_control_supported == false` in every sample

## Qualification Commands (Linux / HA OS SSH)
```bash
python3 -B tools/fast_gate.py --source-only
python3 -B -m pytest -p no:cacheprovider -q
python3 -B -m unittest -v tests/test_remote_worker.py
python3 -B -m tools.benchmark_optimization
python3 -B -m tools.benchmark_s2_study
```

## Blocker Status
- Linux `pytest-homeassistant`, Docker/OCI container build (`amd64`/`aarch64`), Intel N100 168-hour soak, and physical hardware validation remain **BLOCKED / PENDING** until executed on the target environment.
- Live OpenSSL mTLS (`tests/test_remote_worker.py`): **PASSED 10/10 in WSL2 Ubuntu**.
