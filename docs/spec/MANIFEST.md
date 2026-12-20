# Specification manifest

| Document | Version | Local file | SHA-256 | Approval and relationship |
|---|---|---|---|---|
| EHX-MDP-003 | 1.3 Final | [MASTER_DEVELOPMENT_PROMPT.md](MASTER_DEVELOPMENT_PROMPT.md) | `197f0af717fa56cbf6ea814d900c36e025b240c3e55a6cc547799f226d5df6c4` | Owner-supplied operational directive. Consolidates known original requirements, updates, research and architecture amendments. |
| Hardware classes, deployment and acceleration amendment | 1.4 | [AMENDMENT_1_4.md](AMENDMENT_1_4.md) | `4031e22ffeec136d4b62d270cbe6ef0918a8f0bb1f7437cfc2acddc52ed6d0bd` | Owner-supplied amendment. Replaces §28 and takes precedence for hardware, scaling, Tier B topologies, contracts, acceleration, licensing and qualification. |
| EHX-SPEC-003 | 003 / development prompt 1.4 | [SPECIFICATION_UPDATE_003.md](SPECIFICATION_UPDATE_003.md) | `46eb25d66789ab61f26573fcfde392df03af5a37693f552fa1b2d5fe9d6ccf18` | Owner-supplied update dated 2026-12-13. Applies where it explicitly changes earlier requirements, including Warm Sand & Indigo. Retains the roadmap and sixteen intelligence engines. |
| EHX-ACCEL-002 | 1.5 | [ACCELERATED_DEVELOPMENT_1_5.md](ACCELERATED_DEVELOPMENT_1_5.md) | `39dc77e1aa1da23e891ad6aebeffdda419f0aadd37a4ec1b803d025b139740a0` | Owner-supplied accelerated workflow. Adds compact resume, WP1–WP9 delivery, independent validation and Fast Gate. Preserves approved functionality and prohibits physical actuation. |
| EHX-ACCEL-002 multi-stage directive | 2026-12-19 | [MULTI_STAGE_ACCELERATED_DEVELOPMENT.md](MULTI_STAGE_ACCELERATED_DEVELOPMENT.md) | `495d7d54a7623c8837e66f3f8add352bedf86a0f373110c5ebfcfd189fdaa5f0` | Owner-supplied execution scope after upload-5. Extend WP6–WP8, gate WP9 on verified baselines, build once per batch. |
| Original project specification | Unverified | Pending | Pending | Earlier authoritative requirements. |
| Specification Update 001 | 001 | Pending | Pending | Earlier authoritative expansion, including block types and resource parameters. |
| Research & Algorithm Review 001 | 001 | Pending | Pending | Earlier technical guidance. |
| EHX-SPEC-002 | 002 | Pending | Pending | Earlier authoritative update referenced by EHX-MDP-003. |

The supplied documents were copied byte for byte and verified with
`Get-FileHash docs/spec/*.md -Algorithm SHA256`.
See [MISSING.md](MISSING.md) for what cannot yet be reconciled.
