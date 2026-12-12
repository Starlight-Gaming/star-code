# Google Antigravity

## What this is

This page explains how Star Code works in Google Antigravity (the app, the CLI and the IDE) and what has been checked so far. To install, follow [ANTIGRAVITY-INSTALL.md](../ANTIGRAVITY-INSTALL.md).

By default the adapter installs one global plugin in `~/.gemini/config/plugins/star-code/`, so every project you open in Antigravity has it. It can instead install a plugin for one project only, in `.agents/plugins/star-code/`. Star Code never reads or changes Antigravity's own `~/.gemini/config/config.json`. The global plugin and rules paths come from a live check of Antigravity 2.0; Google's published hook guide names only `~/.gemini/config/hooks.json` as a global path.

The plugin holds the eleven Star Code skills, a small `/star-code` command router, an always-on rule that loads Code Privacy first, the hooks and Star Code's own tools. Google's app and its separately installed CLI document this plugin format. [Plugin format](https://antigravity.google/docs/build-plugins/) · [Project discovery](https://antigravity.google/docs/customization-discovery/)

## Install or remove

From the unzipped Star Code release, install globally. `preview` shows the planned paths. `install` refuses to overwrite a file that isn't Star Code's. `uninstall` checks the install receipt (`~/.star-code-install-antigravity.json`) and keeps files you changed.

```sh
python3 -B install.py preview antigravity
python3 -B install.py install antigravity
python3 -B install.py uninstall antigravity
```

For one project only, add an existing project folder after `antigravity` in each command. A global install offers to remove a per-project copy in the folder you run it from, because two plugins named star-code clash.

**Check it in the app:** open a new conversation in a project, find Star Code under **Customizations → Installed** and check that the plugin is turned on. After removal, open another new conversation and check the same place again.

**Check it in the CLI:** run `agy plugin validate --strict .agents/plugins/star-code` (for a per-project install) to check the package. Version 1.5.23 left a project-only copy out of `agy plugin list --json`; that list did include a copy installed through the CLI's own personal plugin manager. These are separate CLI checks. [Manage plugins](https://antigravity.google/docs/plugins/)

## Use it

In a new project, describe what you want to make, select **Start a project** on the plugin's detail page, or type `/star-code start`. Cross-Code reuses known choices and asks only what is missing. Your choices stay in the conversation until you allow a save in the project.

- **Explain code:** type `/star-code explain` with selected lines, or a file and line range.
- **Privacy check:** run `/star-code privacy` before committing, pushing, opening pull requests or issues, or publishing. Or run `python3 -B ~/.gemini/config/plugins/star-code/starcode.py --project . privacy gate` (`python3 -B .agents/plugins/star-code/starcode.py --project . privacy gate` for a per-project install).
- **Assess the project, read-only:** `/star-code starcode-pass`.
- **Everything else:** `design`, `structure`, `clean`, `test`, `review`, `bounds`, `hygiene`, `compression`, `quality`, `status`, `update`, `upgrade` and `versions`, each after `/star-code`. You can also pick a specialist skill directly, for example `/code-tester`.

Google maps skills to slash commands, and its older workflow files are deprecated. [Agent skills](https://antigravity.google/docs/skills/) · [Workflow migration](https://antigravity.google/docs/migration/workflows-to-skills/)

Ordinary messages get the plugin's `rules/AGENTS.md` while the plugin is turned on. That rule holds the instructions from Code Privacy (first), Code Bounds and Plain English, also when installed with `--foundations-only`, plus the path to each skill's full reference material and the project profile. Workspace policies and Antigravity's own permissions still apply. The plugin's `hooks.json` adds session-start, before-tool and stop hooks once the plugin is on; [HOOKS.md](../HOOKS.md) lists what they check. Star Code installs no Git hooks.

Google documents a shared size budget for active rules, which may cause a rule to be shown only as a pointer. A plugin that is turned off, a different workspace or missing file access can also change the result. [Always-on plugin rules](https://antigravity.google/docs/build-plugins/#rules) · [Rule limits](https://antigravity.google/docs/rules/)

During onboarding, Star Code uses Antigravity's selectable `ask_question` control where it is available, and chat choices where it isn't. The starter prompts on the plugin's detail page open a conversation, and Cross-Code collects your project preferences there. [Interaction tools](https://antigravity.google/docs/hooks/)

## What has been checked

These are records from earlier releases. A live check of 0.4's hooks in Antigravity is still to do; see the [0.4 known limitations](../CHANGELOG.md#known-limitations-and-unproven-areas).

### First-project onboarding in 0.1.0-beta.2

In a signed-in app window, a plain project idea brought up the exact beginner welcome and one selectable platform question. The tester clicked Web, allowed the save and checked the profile on disk. A new conversation remembered the bird journal goal, Web, no coding experience and Python, without asking the questions again.

### 0.1.0-beta.1 · 2026-12-03

| Check | What was seen |
| --- | --- |
| Project installer | Installed the plugin into an empty project. Uninstall with the same release removed every Star Code file and left the test folder empty. |
| CLI validation | Version 1.5.23 passed `plugin validate --strict --json`. It found 11 skills and one rule, with no errors and no warnings. Its one note was about the default icon. |
| CLI plugin manager | In an isolated test profile, installing from a local path listed Star Code as turned on, with all eleven skills and the rule. Uninstalling in the CLI emptied the list again. This uses the personal scope; the project setup above keeps its own project-relative paths. |
| CLI listing of a project-only copy | `plugin list --json` returned an empty list for the project-only copy, although the CLI validated that exact folder. Using the plugin from this place in a signed-in CLI session is still unchecked. |

In app version 2.37.0, a supervised, signed-in test opened a new project holding only the made-up stock-counter example and the Star Code files. An ordinary request returned the two selected source lines and correctly explained the subtraction and the zero floor. In a follow-up with file and tool calls ruled out, the assistant named Code Bounds and Plain English and gave a specific instruction from each. The onboarding preview used the given platform, experience and language, asked no repeat questions, introduced `/explain` and left the profile unsaved. Its welcome contained the required words; the portable CLI tests check the exact characters separately.

The beta.1 trial called Star Code in conversation. It did not use the slash picker or repeat the desktop conversation after removal. To recheck locally, start a new project session, make a read-only ordinary request and look at its reply and the tool calls you can see.
