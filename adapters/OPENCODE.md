# OpenCode

## Use it in a project

From the extracted Star Code folder, replace `example-project` with the path of an existing project you control. Preview the destinations before installation.

```sh
python3 -B install.py preview opencode example-project
python3 -B install.py install opencode example-project
```

Open that project in OpenCode Desktop or start the terminal client there. Start a fresh session. Project startup guidance loads from `AGENTS.md`, specialist skills from `.opencode/skills/`, and named commands from `.opencode/commands/`. The install also includes a local copy of the shared protocol and the portable runtime.

The installer protects existing files, including an existing `AGENTS.md`. If the preview reports a conflict, use the portable manual adapter. With the project owner's approval, the project's existing instructions can include the manual adapter's foundation guidance. Open a fresh session after changing startup instructions.

## Request work

Describe a new project in your own words, or type `/` and choose **/star-start** (“Start a project with Star Code”) to begin. Cross-Code uses known answers, asks only the missing choices and offers to save confirmed preferences to this project. Run `/star-privacy` (or `python3 -B .opencode/starcode.py --project . privacy gate`) before committing, pushing or publishing. For example, use `/star-explain src/example.py lines 3–6` to learn from your own source. The other commands are `/starcode-pass`, `/star-design`, `/star-structure`, `/star-clean`, `/star-test`, `/star-review`, `/star-bounds`, `/star-hygiene`, `/star-compression`, `/star-quality`, `/star-status`, `/star-update`, `/star-upgrade` and `/star-versions`. OpenCode's terminal interface documents custom slash commands. If your desktop composer does not offer the custom command, ask in text to run the matching Star Code workflow, for example “Use Cross-Code to get me started.” To invoke one skill directly, name its ID, such as `@code-privacy` or `@code-design`. [Commands](https://opencode.ai/docs/commands/) · [Skills](https://opencode.ai/docs/skills/) · [Desktop and CLI](https://opencode.ai/docs/)

The project startup file contains all three canonical foundation texts in order—Code Privacy first, then Code Bounds and Plain English (including in `--foundations-only` mode)—with their reference links pointed at the installed copies. Ordinary requests receive these rules before choosing a specialist. The skills tool obeys the selected agent's permissions. Turning off project instructions or choosing a configuration that overrides a skill can prevent loading. Check which project is open if the expected instructions are missing. [Instructions](https://opencode.ai/docs/instructions/) · [Skill loading and precedence](https://opencode.ai/docs/skills/)

Onboarding uses selectable questions when the client provides the interactive question form and its permission allows it. Text choices work on other surfaces. Dismissing a form leaves that decision pending. [Question tool](https://opencode.ai/docs/tools/#question)

OpenCode also supports executable plugins. This adapter uses native instructions, skills and prompt commands and needs no executable plugin hook, package download or change to the host's permissions. Tool, filesystem and network access still depend on the host, its environment and the owner's authorization. [Plugins](https://opencode.ai/docs/plugins/) · [Permissions](https://opencode.ai/docs/permissions/)

## Check a new installation

Open a fresh session in a small synthetic project. Without naming a skill, ask “I want to understand this project. Please only read it.” Inspect the activity log for Code Privacy (first), Code Bounds and Plain English loading before any changes. Check that the response respects the read-only request and uses everyday wording. Next, type `/star-start` with a platform already supplied and check that the question is skipped. Use `/star-explain` with a short source range and compare its displayed lines with the original file. These observations distinguish native command discovery from the response you actually receive.

## Remove it

```sh
python3 -B install.py uninstall opencode example-project
```

Use the same extracted beta bundle for removal. Review any files the installer reports as locally modified. Start a fresh session in the project after removal. Existing chat history can still contain previously loaded guidance.

## First-project onboarding in beta.2

A signed-in request through the desktop session service started onboarding from the project idea alone. The service presented a native form for the missing platform, accepted Web, and presented a separate save choice. A fresh session recalled the goal, platform, experience and language. These observations establish the form exchange and saved profile through the service. The desktop window subsequently displayed the exact welcome and both answered question cards, with the browser and Save in this project selections. Those answers were submitted through the native session service. A second desktop trial displayed selectable platform buttons, a skip option and a free-text field. Clicking the browser option and Submit produced an answered card with the selected value. A repeat installation in a folder already open in the app exposed a discovery issue. Its native skill list omitted Code Bounds, Plain English and Cross-Code. The session could still read their installed project files. If a reinstalled project shows this pattern, open it in a fresh runtime after finishing active work. An explicit permission denial still applies.

## Beta.1 verification

Official OpenCode v2 documentation was checked on December 3, 2026. The desktop bundle and its command-line runtime reported version 2.4.2. An authenticated, isolated native runtime discovered all ten skills and twelve commands in a synthetic project; an unauthenticated registry request returned HTTP 401.

A private synthetic provider received both complete foundation texts on the first ordinary request, before any tool call. The captured startup file had SHA-256 `5f1635fb79eb55fb7c90035bb6ea9d77c3021c24253447360677881bae5dc7c9`. The real skill tool also returned both installed skill bodies when the scripted provider requested them. The host expanded `/star-explain` with its source argument. A scripted `/star-start` turn round-tripped one experience choice through the native form service. The installer removed all 54 owned files from the fixture. A fresh runtime then returned zero Star Code skills and commands, returned HTTP 404 for the removed command, and sent an ordinary prompt without either foundation ID.

These beta.1 checks exercised the runtime included with the desktop app. They did not render its desktop question form or measure whether a real model would choose the correct questions, explain the code accurately, or consistently follow the rules. The portable conformance suite checks the project profile and question-skipping logic separately.


In a supervised Desktop 2.4.2 session, the initially selected provider returned an insufficient-credit error. An available free model answered the same ordinary request in the same synthetic project. The visible tool trace named both `code-bounds` and `plain-english`, alongside an existing host skill. The answer showed the selected source and correctly explained subtraction, the zero floor and the lack of a caller in that file. This verifies one real desktop interaction. The form round trip above used a scripted provider.
