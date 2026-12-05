# Star Code (`v0.4-experimental` — The Efficiency Update)

> **Experimental channel (`Experimental` branch):** Active development (`0.4.0-experimental.1`). Has **not** entered formal `Testing` or received an independent privacy/security audit. For recommended releases use **`main` (Stable)**; for release candidates undergoing audit use **`Testing`**.

Bring your idea. Star Code helps you decide what to build, protect your privacy, understand the code, and check whether the result actually works. You can start with one question, ask for a candid review, or use the whole workflow.

- **Public contracts & CLI:** [`API_MAP.md`](API_MAP.md)
- **Internal architecture & verification matrix:** [`CODE_MAP.md`](CODE_MAP.md)
- **Code Privacy transparency & limits:** [`PRIVACY.md`](PRIVACY.md)
- **License:** [MIT License](LICENSE)

## Describe your idea

After setup, open a fresh chat in your project and describe what you want to make. For example, “I’ve never coded. I want to make a bird journal in Python.” Star Code can use those details and ask where your journal should run. Choose an answer, type your own, or skip it. If you let Star Code remember the choices, the next chat can pick up from there. A quick code question still gets a direct answer.

## Get started

Unzip the release and choose an existing project folder you want to work in. The [integration guide](adapters/README.md) lists available setups, setup-specific commands and verified limitations. The command-line tools use Python 3.9 or later and its standard library with zero third-party dependencies. The eleven canonical skills are readable Markdown.

For the manual setup, run these commands from the extracted bundle, replacing `PROJECT` with your project folder. Quote paths that contain spaces. Preview lists the files before installation.

```sh
python3 -B install.py preview manual "PROJECT"
python3 -B install.py install manual "PROJECT"
python3 -B install.py upgrade manual "PROJECT"
```

When an existing project already has an `AGENTS.md` (for Codex or OpenCode), pass `--merge-instructions` to append Star Code inside `<!-- star-code:start -->` / `<!-- star-code:end -->` markers while preserving your existing rules untouched. For mature codebases that do not need first-project onboarding in the always-on rule, pass `--foundations-only` to load **all three mandatory foundations** (`code-privacy` first, then `code-bounds` and `plain-english`) on every turn while keeping `cross-code` and `start` available on demand.

Open the generated `star-code/START.md` in your project and add its foundation block to your environment's project instructions. A conversation-only environment can accept the instructions and selected skill files at the beginning of a chat. Describe your idea in your own words. If you have already picked a platform or language, include it. Onboarding asks only for the choices it still needs (max three questions—no compulsory privacy or map setup prompts).

Select some code and ask **“Explain this code in my project.”** You’ll see your selected lines followed by what they do, why they are there, and how they help your project (with Code Privacy automatically refusing or redacting private credentials, keys or personal data). If a caller or requirement is missing, the explanation tells you what is uncertain. On a host with file access, you can give a project-relative filename and line numbers instead.

## Choose the work

| Request | What you receive |
| --- | --- |
| `privacy` | Local read-only privacy scan, Git metadata/history check and fail-closed publication gate |
| `start` | A few project choices, a revisable profile and a small roadmap |
| `design` | Requirements, public contracts with minimal examples, alternatives and acceptance checks |
| `structure` | Responsibilities, dependencies, navigable maps and a bounded migration plan |
| `clean` | An authorized, local readability improvement with preserved contracts and incremental map updates |
| `test` | Reproducible revision-bound results tied to the source, including failures and unrun checks |
| `review` | Independent findings (correctness/privacy, maintainability, docs), priority and closure criteria |
| `bounds` | Current scope, permissions, default project map policy, owners and holds |
| `explain` | Your original selection (when safe) and a grounded plain-English explanation |
| `hygiene` | A protected inventory and recovery plan for authorized cleanup |
| `starcode-pass` | Coordinated read-only project assessment (`quick`, `comprehensive`, `followup`) with coverage limits and optional roadmap |
| `compression` | Comparable footprint measurements, archive privacy check and quality/speed verification |
| `quality` | One coordinated pass with an owner and evidence for each stage |
| `status` | Recorded progress, privacy state, open findings and the revision checked |
| `update` | Read-only check showing installed and latest compatible official versions and changelog |
| `upgrade` | Preview and, with explicit approval, install the latest compatible official release |
| `versions` | Pick a compatible official release (including older versions) to preview or install safely |

**Code Privacy** (loaded first), **Code Bounds**, and **Plain English** apply throughout on every supported host. Code Bounds keeps `API_MAP.md` (public contracts) and `CODE_MAP.md` (internal structure) enabled by default—updated incrementally alongside authorized edits unless you explicitly opt out per project (`start --maps off --save` or `workflow map-config --enabled off`). A review is read-only by default. An ordinary task pause holds only dependent work while independent authorized work continues; a **confirmed Code Privacy incident** immediately pauses the entire affected project until explicit owner remediation and resume approval. Star Code installs no automatic host or Git hooks by default; if you want a hard workflow-store gate before recording sign-off, pass `--require-recheck` to `starcode.py --project "PROJECT" workflow signoff`.

## Portable tools

From the extracted bundle, run read-only checks or preview onboarding against an existing project. Add `--save` only when you want project choices remembered. Your coding environment supplies the reasoning and performs authorized engineering work.

```sh
python3 -B starcode.py --project "PROJECT" privacy gate
python3 -B starcode.py --project "PROJECT" start "A stock counter for the web" --platform web --experience never --language recommend
python3 -B starcode.py --project "PROJECT" ask "Help me understand the next step."
python3 -B starcode.py --project "PROJECT" status
python3 -B starcode.py --project "PROJECT" workflow morning
python3 -B starcode.py --project "PROJECT" audit instructions
python3 -B starcode.py --project "PROJECT" audit shortcuts
python3 -B starcode.py --project "PROJECT" learn --form
python3 -B starcode.py --project "PROJECT" update
python3 -B starcode.py --project "PROJECT" upgrade
python3 -B starcode.py --project "PROJECT" versions --form
```

Try the read-only source selection on the bundled synthetic example:

```sh
python3 -B starcode.py --project examples explain count.py 1 2
```

The [workflow protocol](shared/protocol.md) covers the private project record (`.star-code/workflow.sqlite3`), worker privacy handshakes, incident pauses, approvals, coverage, findings, handoffs and morning summaries. Each skill includes its own instructions and focused references.

## Removal, verification and license

Remove an installation with `install.py uninstall`; it validates the signed project receipt, protects modified files and restores any delimited merged `AGENTS.md` section cleanly. Your project profile, workflow records and optional `.star-code/privacy.json` remain untouched.

```sh
python3 -B install.py uninstall manual "PROJECT"
python3 -B -m unittest discover -s tests
python3 -B tests/synthetic_bench.py --mode deterministic
python3 -B pack.py verify "PATH-TO-RELEASE.zip"
```

Run tests from a disposable extracted copy. They create and remove synthetic directories there. The local installer uses hard links for exclusive file creation and recovery; its destination must support hard links and keep generated files on one filesystem. `pack.py verify` checks exact archive membership, metadata, `MANIFEST.sha256` digests and privacy rules across operating systems; pass `--strict-repro` when also checking identical compressor bytes on the same zlib runtime. Star Code is released under the [MIT License](LICENSE), which ships inside every bundle and adapter render. See the [integration guide](adapters/README.md) for evidence from each launch platform.
