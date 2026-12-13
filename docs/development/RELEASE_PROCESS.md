# Local development releases

Run the local build and validate the generated files.

```text
python -B tools/package_dev.py
python -B -m tools.check_app_manifest
python -B -m tools.check_packages
```

With the project's pinned Linux Home Assistant environment, add
`--home-assistant` to run the integration fixture from the manual ZIP.
The archive validator checks member names, byte-for-byte contents and
release checksums before extraction. It queries both extracted engine
layouts for their version without opening a network listener.

Version `0.7.0` generates four archive layouts, a release manifest and a
SHA-256 checksum file under `dist`. The integration, application and
standalone worker remain independent. Standalone and LAN deployment use
the same CPU image recipe. The private Marketplace candidate includes
only Marketplace metadata and integration files. Its public identity and
the approval to publish are pending. CI runs tests and local build checks.

| Component | Version authority |
|---|---|
| Product and channel | `tools/release.json` |
| HA integration | Integration `manifest.json` |
| Minimum Core version | `hacs.json` |
| Engine and generated Supervisor manifest | `ehx_worker.ENGINE_VERSION` |
| Compute wire compatibility | `ehx_core/worker_wire.py` |
| Home Assistant entry and SQLite schema | Integration `const.py` and `storage.py` |
| Blocks, model artifact envelope and tariff rules | Domain contract constants |
| Frontend assets and safety catalog | Content hashes in the release manifest |

## Compatibility matrix

| Client | Engine | Result |
|---|---|---|
| 0.7.0 | API 1, wire schema 1 with engine version | Negotiates v1 and returns authenticated engine metadata to the caller |
| 0.7.0 | API 1, wire schema 1 with legacy metadata | Negotiates v1 and treats engine version as unknown |
| 0.7.0 | Different API or wire schema | Rejects negotiation or incompatible responses. Native local operation remains independent. |

The current channel is **Developer**. Beta requires appropriate integration
validation. Stable requires applicable product and production qualification.
Container build, image SBOM and dependency license inventory remain pending.
Project license is undecided. Publication requires an owner decision.

Distribution and manifest references checked on 2026-12-13 for Home
Assistant 2026.11 and 2026.12. [Marketplace](https://contributors.home-assistant.io/marketplace/) · [Marketplace layout](https://contributors.home-assistant.io/marketplace/reference/repository-structure/) · [Supervisor manifest](https://contributors.home-assistant.io/apps/reference/configuration/) · [App assets and translations](https://contributors.home-assistant.io/apps/guides/presentation/)
