# Google Antigravity

This adapter creates a workspace plugin in `.agents/plugins/star-code/`. Open the folder you installed into as an Antigravity project. The plugin contains the eleven Star Code skills, a small `/star-code` command router, a startup rule loading Code Privacy first, and the portable coordinator. Google's App and its separately installed CLI document this local plugin format. [Plugin format](https://antigravity.google/docs/build-plugins/) · [Project discovery](https://antigravity.google/docs/customization-discovery/)

## Set up or remove

From the extracted Star Code folder, substitute an existing project for `PROJECT`. Preview shows the planned paths. Install refuses unowned file collisions. Uninstall checks its file receipt and protects edits.

```sh
python3 -B install.py preview antigravity PROJECT
python3 -B install.py install antigravity PROJECT
python3 -B install.py uninstall antigravity PROJECT
```

Open a fresh conversation in the installed project. In the **App**, find Star Code under **Customizations → Installed** and check that the plugin is enabled. After removal, open another fresh conversation and check the same project again. In the **CLI**, start in the installed project and run `agy plugin validate --strict .agents/plugins/star-code` to check the package. Version 1.5.23 omitted a workspace-only copy from `agy plugin list --json`. That list did include a copy installed through the CLI's separate personal plugin manager. These are separate CLI checks. [Manage plugins](https://antigravity.google/docs/plugins/)

## Use it

In a new project, describe what you want to make, select **Start a project** on the plugin detail page, or type `/star-code start`. Cross-Code reuses known choices and asks only what is missing. Confirmed choices stay in the conversation until you permit a project-local save. For a one-off explanation, type `/star-code explain` with selected lines or a file and line range. Run `/star-code privacy` (or `python3 -B .agents/plugins/star-code/starcode.py --project . privacy gate`) before committing, pushing, opening PRs/issues or publishing, or `/star-code starcode-pass` for a strictly read-only project assessment. The other actions are `design`, `structure`, `clean`, `test`, `review`, `bounds`, `hygiene`, `compression`, `quality`, `status`, `update`, `upgrade` and `versions`. You can also select a specialist directly, for example `/code-tester`. Google maps skills to slash commands. Its earlier workflow files are deprecated. [Agent skills](https://antigravity.google/docs/skills/) · [Workflow migration](https://antigravity.google/docs/migration/workflows-to-skills/)

Ordinary messages receive the plugin's `rules/AGENTS.md` while it is enabled. That rule contains the instructions from Code Privacy (first), Code Bounds and Plain English—including when installed with `--foundations-only`—plus the path to each skill's full reference material and the project profile. Workspace policies and host permissions still apply, and Star Code installs no automatic Git or host hooks. Google documents a shared budget for active rules that may cause a rule to be shown as a pointer. A disabled plugin, a different workspace or unavailable file access can affect the result. [Always-on plugin rules](https://antigravity.google/docs/build-plugins/#rules) · [Rule limits](https://antigravity.google/docs/rules/)

During onboarding, the adapter requests the host's selectable `ask_question` control when available. Chat choices cover sessions that omit it. The plugin's detail-page starter prompts launch a conversation. Project preferences are collected by Cross-Code in that conversation. [Interaction tools](https://antigravity.google/docs/hooks/)

## First-project onboarding in beta.2

In a signed-in App window, a natural project idea triggered the exact beginner welcome and one selectable platform question. The tester clicked Web, authorized the save, and verified the profile on disk. A fresh conversation recalled the bird journal goal, Web, no prior coding experience and Python without asking the questions again.

## Beta.1 evidence and limits · 2026-12-03

| Check | Observation |
| --- | --- |
| Workspace installer | Installed the plugin into a blank project. Uninstall with the matching bundle removed all managed files and left the fixture empty. |
| Native CLI validation | Version 1.5.23 passed `plugin validate --strict --json`. It found 11 skills and one rule, with zero errors and zero warnings. Its one informational note concerned the default icon. |
| Native CLI manager | In an isolated test profile, local-path installation listed Star Code as enabled with all eleven skills and the rule. Native uninstall returned the list to empty. This operation uses personal scope, and the recommended project setup above keeps its own workspace-relative paths. |
| Workspace-only CLI listing | `plugin list --json` returned an empty list for the workspace-only copy. The CLI validated that exact directory. Runtime use from this placement in a signed-in CLI session remains unverified. |

In App 2.37.0, a supervised signed-in test opened a fresh local project containing only the synthetic stock-counter fixture and its integration files. An ordinary request produced the two selected source lines and correctly explained subtraction and the zero floor. In a follow-up with file and tool calls expressly excluded, the assistant named Code Bounds and Plain English and gave a specific instruction from each. The onboarding preview used the provided platform, experience and language, asked no repeat questions, introduced `/explain`, and left the profile unsaved. Its displayed welcome contained the required words. The portable CLI tests verify the literal characters independently.

The beta.1 trial used conversational invocation. It did not exercise the slash picker or repeat the desktop conversation after removal. For a local recheck, start a fresh project session, make a read-only ordinary request and inspect its reply and available tool trace.
