# Star Code

Bring your idea. Star Code helps you decide what to build, understand the code, and check whether the result actually works. You can start with one question, ask for a candid review, or use the whole workflow.

## Describe your idea

After setup, open a fresh chat in your project and describe what you want to make. For example, “I’ve never coded. I want to make a bird journal in Python.” Star Code can use those details and ask where your journal should run. Choose an answer, type your own, or skip it. If you let Star Code remember the choices, the next chat can pick up from there. A quick code question still gets a direct answer.

## Get started

Unzip the beta and choose an existing project folder you want to work in. The [integration guide](adapters/README.md) lists available setups, setup-specific commands and verified limitations. The command-line tools use Python 3.9 or later and its standard library. The skills themselves are readable Markdown.

For the manual setup, run these commands from the extracted bundle, replacing `PROJECT` with your project folder. Quote paths that contain spaces. Preview lists the files before installation.

```sh
python3 -B install.py preview manual "PROJECT"
python3 -B install.py install manual "PROJECT"
python3 -B install.py upgrade manual "PROJECT"
```

When an existing project already has an `AGENTS.md` (for Codex or OpenCode), pass `--merge-instructions` to append Star Code inside `<!-- star-code:start -->` / `<!-- star-code:end -->` markers while preserving your existing rules untouched. For mature codebases that do not need first-project onboarding in the always-on rule, pass `--foundations-only` to load only Code Bounds and Plain English on every turn while keeping `cross-code` and `start` available on demand.

Open the generated `star-code/START.md` in your project and add its foundation paragraph to your environment's project instructions. A conversation-only environment can accept the instructions and selected skill files at the beginning of a chat. Describe your idea in your own words. If you have already picked a platform or language, include it. Onboarding asks only for the choices it still needs.

Select some code and ask **“Explain this code in my project.”** You’ll see your selected lines followed by what they do, why they are there, and how they help your project. If a caller or requirement is missing, the explanation should tell you what is uncertain. On a host with file access, you can give a project-relative filename and line numbers instead.

## Choose the work

| Request | What you receive |
| --- | --- |
| `start` | A few project choices, a revisable profile and a small roadmap |
| `design` | Requirements, alternatives and observable acceptance checks |
| `structure` | Responsibilities, dependencies and a bounded migration plan |
| `clean` | An authorized, local readability improvement with preserved contracts |
| `test` | Results tied to the source, including failures and unrun checks |
| `review` | Independent findings, evidence, priority and closure criteria |
| `bounds` | Current scope, permissions, owners and holds |
| `explain` | Your original selection and a grounded explanation |
| `hygiene` | A protected inventory and recovery plan for authorized cleanup |
| `compression` | Comparable footprint measurements and checks on quality and speed |
| `quality` | One coordinated pass with an owner and evidence for each stage |
| `status` | Recorded progress, open findings and the revision checked |
| `update` | Read-only check showing installed and latest compatible official versions and changelog |
| `upgrade` | Preview and, with explicit approval, install the latest compatible official release |
| `versions` | Pick a compatible official release (including older versions) to preview or install safely |

Code Bounds and Plain English apply throughout. A review is read-only by default. A bounded grant can carry routine work across skills and workers. A held action keeps its reason while independent authorized work continues. A plan or a passing check grants no release authority. Star Code installs no host hooks by default, so the coordinated `quality` order is model-honored guidance; if you want a hard workflow-store gate before recording sign-off, pass `--require-recheck` to `starcode.py --project "PROJECT" workflow signoff`.

## Portable tools

From the extracted bundle, preview an onboarding response against an existing project. Add `--save` if you want those project choices remembered. An ordinary request uses the foundations. The terminal prints host instructions for tasks that need engineering judgment. Your coding environment supplies the reasoning and performs the authorized work.

```sh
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

Try the read-only source selection on the bundled synthetic example. The terminal prints the exact lines and gives the receiving host instructions for the explanation. A host can also supply its already-grounded text with `--explanation`.

```sh
python3 -B starcode.py --project examples explain count.py 1 2
```

The [workflow protocol](shared/protocol.md) covers the private project record, approvals, coverage, findings, handoffs and the morning summary. Each skill includes its own instructions and focused references. You can give an environment a single specialist with the two foundations. The conventional public and internal project maps, when needed, are `API_MAP.md` and `CODE_MAP.md`.

## Removal, verification and license

Remove an installation with `install.py uninstall`; it validates the signed project receipt, protects modified files and restores any delimited merged `AGENTS.md` section cleanly. Keep your project profile and workflow evidence for as long as you need them.

```sh
python3 -B install.py uninstall manual "PROJECT"
python3 -B -m unittest discover -s tests
python3 -B tests/synthetic_bench.py --mode deterministic
python3 -B pack.py verify "PATH-TO-BETA.zip"
```

Run tests from a disposable extracted copy. They create and remove synthetic directories there. The local installer uses hard links for exclusive file creation and recovery. Its destination must support hard links and keep the generated files on one filesystem. `pack.py verify` checks exact archive membership, metadata, `MANIFEST.sha256` digests and privacy rules across operating systems; pass `--strict-repro` when also checking identical compressor bytes on the same zlib runtime. Star Code is released under the [MIT License](LICENSE), which ships inside every bundle and adapter render. See the [integration guide](adapters/README.md) for evidence from each launch platform.
