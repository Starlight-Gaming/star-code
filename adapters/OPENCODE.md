# OpenCode

## What this is

This page explains how Star Code works in OpenCode (the desktop app and the terminal client) and what has been checked so far. To install, follow [OPENCODE-INSTALL.md](../OPENCODE-INSTALL.md). Star Code adds skills, commands, a hook plugin and a section in `AGENTS.md`.

## Install

From the unzipped Star Code release, install globally into `~/.config/opencode` (or under `XDG_CONFIG_HOME`), for every project. `preview` shows where each file goes before anything is written.

```sh
python3 -B install.py preview opencode
python3 -B install.py install opencode
```

For one project only, add the path of an existing project you control, for example `python3 -B install.py install opencode example-project`. Then the project's own `AGENTS.md`, `.opencode/skills/`, `.opencode/commands/` and `.opencode/plugins/` are used.

Open a project in OpenCode desktop, or start the terminal client there, and start a new session. The startup guidance loads from `AGENTS.md` (`~/.config/opencode/AGENTS.md` for a global install), the specialist skills from the `skills/` folder and the named commands from the `commands/` folder. The install also includes a copy of the shared protocol and Star Code's own tools.

Where `AGENTS.md` already exists, Star Code adds its section between `<!-- star-code:start -->` and `<!-- star-code:end -->` and leaves the rest alone; uninstall takes out only that section. If `preview` reports a conflict with a file that isn't Star Code's, you can use the manual setup instead: with the project owner's approval, add the manual setup's foundation guidance to the project's existing instructions. Open a new session after changing startup instructions.

## Use it

Describe a new project in your own words, or type `/` and choose **/star-start** ("Start a project with Star Code"). Cross-Code uses answers you already gave, asks only the missing choices and offers to save your confirmed preferences in this project.

- **Privacy check:** run `/star-privacy` before committing, pushing or publishing, or run `python3 -B ~/.config/opencode/starcode.py --project . privacy gate` (`python3 -B .opencode/starcode.py --project . privacy gate` for a per-project install).
- **Explain your own code:** for example `/star-explain src/example.py lines 3–6`.
- **Everything else:** `/starcode-pass`, `/star-design`, `/star-structure`, `/star-clean`, `/star-test`, `/star-review`, `/star-bounds`, `/star-hygiene`, `/star-compression`, `/star-quality`, `/star-status`, `/star-update`, `/star-upgrade` and `/star-versions`.

OpenCode's terminal interface documents custom slash commands. If your desktop composer doesn't offer a custom command, ask in text for the matching Star Code workflow, for example "Use Cross-Code to get me started." To call one skill directly, name it, such as `@code-privacy` or `@code-design`. [Commands](https://opencode.ai/docs/commands/) · [Skills](https://opencode.ai/docs/skills/) · [Desktop and CLI](https://opencode.ai/docs/)

The startup file holds all three foundation texts in order (Code Privacy first, then Code Bounds and Plain English, also in `--foundations-only` mode), with their reference links pointing at the installed copies. Ordinary requests get these rules before a specialist is chosen. The skills tool follows the selected agent's permissions. Turning off project instructions, or a setting that overrides a skill, can stop them loading. If the instructions you expect are missing, check which project is open. [Instructions](https://opencode.ai/docs/instructions/) · [Skill loading and precedence](https://opencode.ai/docs/skills/)

Onboarding uses selectable questions when the client offers its question form and its permissions allow it, and text choices elsewhere. Dismissing a form leaves that choice open. [Question tool](https://opencode.ai/docs/tools/#question)

## The hook plugin

The adapter also adds a plugin, `star-code.ts`, in the `plugins/` folder, which OpenCode loads at startup. It calls `shared/hooks.py` to load the foundations into each request and to check writes and shell commands before they run ([HOOKS.md](../HOOKS.md)). It follows the OpenCode v2 plugin documentation but has **not yet been checked in a live session**. An OpenCode version without those hooks falls back to the instructions, skills and commands. The plugin downloads no packages and changes none of OpenCode's permissions. Tool, file and network access still depend on OpenCode, its environment and what the owner allows. [Plugins](https://opencode.ai/docs/plugins/) · [Permissions](https://opencode.ai/docs/permissions/)

## Check a new install

1. Open a new session in a small made-up project.
2. Without naming a skill, ask "I want to understand this project. Please only read it."
3. In the activity log, check that Code Privacy (first), Code Bounds and Plain English load before any change, that the reply respects the read-only request, and that it uses everyday words.
4. Type `/star-start` with a platform already given, and check that the platform question is skipped.
5. Use `/star-explain` with a short source range and compare the lines it shows with the original file.

These checks tell apart OpenCode finding the commands from the reply you actually get.

## Remove

```sh
python3 -B install.py uninstall opencode
```

Add the project's path for a per-project install. Use the same unzipped release you installed from. Review any files the installer reports as changed. Start a new session after removal; earlier chat history can still hold guidance that was loaded before.

## What has been checked

These are records from earlier releases. A live check of 0.4's hook plugin is still to do; see the [0.4 known limitations](../CHANGELOG.md#known-limitations-and-unproven-areas).

### First-project onboarding in 0.1.0-beta.2

A signed-in request through the desktop session service started onboarding from the project idea alone. The service showed a built-in form for the missing platform, accepted Web, and showed a separate save choice. A new session remembered the goal, platform, experience and language. This shows the form exchange and the saved profile working through the service. The desktop window later showed the exact welcome and both answered question cards, with the browser and "Save in this project" selected; those answers were sent through the session service. A second desktop trial showed selectable platform buttons, a skip option and a free-text field, and clicking the browser option and Submit produced an answered card with that value.

Installing again into a folder already open in the app showed a discovery problem: OpenCode's skill list left out Code Bounds, Plain English and Cross-Code, although the session could still read their installed files. If a reinstalled project shows this, open it in a new OpenCode process after finishing active work. A permission you explicitly denied still applies.

### 0.1.0-beta.1

The official OpenCode v2 documentation was checked on December 3, 2026. The desktop app and its command-line runtime reported version 2.4.2. A signed-in, isolated runtime found all ten skills and twelve commands of that release in a made-up project; an unauthenticated registry request returned HTTP 401.

A private made-up model server received both complete foundation texts on the first ordinary request, before any tool call. The startup file it captured had SHA-256 `5f1635fb79eb55fb7c90035bb6ea9d77c3021c24253447360677881bae5dc7c9`. The real skill tool also returned both installed skill texts when the scripted server asked for them. OpenCode expanded `/star-explain` with its source argument, and a scripted `/star-start` turn sent one experience choice through the built-in form service and back. The installer removed all 54 Star Code files from the test project. A new runtime then found no Star Code skills or commands, returned HTTP 404 for the removed command, and sent an ordinary prompt without either foundation.

These beta.1 checks used the runtime bundled with the desktop app. They did not show its desktop question form, or measure whether a real model would choose the right questions, explain code accurately or follow the rules consistently. The portable tests check the project profile and question-skipping logic separately.

In a supervised desktop 2.4.2 session, the first model provider returned an insufficient-credit error. A free model answered the same ordinary request in the same made-up project. The visible tool calls named both `code-bounds` and `plain-english`, next to an existing skill of the app. The answer showed the selected source and correctly explained the subtraction, the zero floor and that no caller was in that file. This confirms one real desktop interaction; the form exchange above used a scripted server.
