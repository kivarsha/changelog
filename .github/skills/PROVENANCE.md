# Skill provenance

Vendored byte-for-byte at pinned SHA. Bump procedure: ADR 0012.
Omitted from every skill: upstream `agents/openai.yaml` (not used by Copilot).
`LICENSE` (and `NOTICE` for Apache-2.0) copied from upstream repo at same SHA.

| Skill | Source | Path | SHA | License |
|---|---|---|---|---|
| `caveman` | https://github.com/JuliusBrussee/caveman | `skills/caveman` | `35c0b3066f039a5e49f07faec2585270da15e37f` (v5.1.0) | Apache-2.0 |
| `caveman-commit` | https://github.com/JuliusBrussee/caveman | `skills/caveman-commit` | `35c0b3066f039a5e49f07faec2585270da15e37f` (v5.1.0) | Apache-2.0 |
| `humanizer` | https://github.com/blader/humanizer | `SKILL.md` (repo root) | `3e5f816b5609c4002aebb69f12c6476fe3347d0a` | MIT |
| `pr` | https://github.com/mattpocock/skills | `skills/engineering/pr` | `e484a8095543718ced436b9b49a8160ed4554000` | MIT |
| `writing-for-agents` | https://github.com/mattpocock/skills | `skills/productivity/writing-for-agents` | `321658273cb1d20b76026717d027d505790106d4` | MIT |
| `review-ios-ui-apple-hig` | https://github.com/bastos/skills | `review-ios-ui-apple-hig` | `e9c91a6d0555597f9a2fbf1939237ee5e97810a4` | MIT |
| `ios-accessibility` | https://github.com/dadederk/iOS-Accessibility-Agent-Skill | `ios-accessibility` | `dcc3a36ce1d0099341d545c1af4eb5a8c989bf66` | MIT (upstream `LICENSE.txt`) |
| `diagnose-ci-gate` | https://github.com/github/awesome-copilot | `skills/diagnose-ci-gate` | `b75bd8c4a8f7e8e2911ada27566bc7aba7909d8f` | MIT |

Intake gate (ADR 0010 owner summary applies): no scripts, no symlinks, no
`allowed-tools`, no hidden Unicode in the vendored tree.
