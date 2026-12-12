# ChatGPT desktop and Codex

## What this is

This page explains how Star Code works in Codex (the ChatGPT desktop app's Codex view and Work, the Codex CLI and IDEs) and in ordinary ChatGPT chat, and what has been checked so far. To install, follow [CHATGPT-INSTALL.md](../CHATGPT-INSTALL.md). In Codex, Star Code is a plugin with hooks plus a section in `AGENTS.md`. In ordinary ChatGPT chat and cloud Work, you add Star Code's instructions to a project yourself.

The new desktop app offers Chat, Work and a separate Codex view. What you can use depends on your account and workspace settings, and the classic desktop app has a different set of features. The official documentation was checked on 2026-12-03. [Desktop app overview](https://help.openai.com/en/articles/20001276-moving-to-the-new-chatgpt-desktop-app)

## Contents

- [Install for Codex and local Work](#install-for-codex-and-local-work)
- [Use it in Codex](#use-it-in-codex)
- [Ordinary chat, cloud Work and project instructions](#ordinary-chat-cloud-work-and-project-instructions)
- [Remove](#remove)
- [What has been checked](#what-has-been-checked)

## Install for Codex and local Work

From the unzipped release, preview the files, then install globally, for every project:

```sh
python3 -B install.py preview chatgpt
python3 -B install.py install chatgpt
```

This puts the plugin in `~/.codex/plugins/star-code` (or under `CODEX_HOME`), adds its entry to your personal plugin list `~/.agents/plugins/marketplace.json` (your other entries stay), and adds a marked section to `~/.codex/AGENTS.md`. Then, in **Plugins**, pick your personal list and install Star Code from it.

To install into one project folder instead, add it after `chatgpt`, for example `python3 -B install.py install chatgpt demo`. A per-project install adds the project's plugin list in `.agents/plugins/marketplace.json`, the plugin in `plugins/star-code`, and a section in `AGENTS.md`. Where `AGENTS.md` or the plugin list already exists, Star Code adds only its own section or entry and leaves the rest alone; uninstall takes out only those parts. Any other file already at one of Star Code's own paths stops the install.

Open the project in local Work or Codex. Restart the desktop app when convenient so it refreshes its plugin list. In **Plugins**, select the **Star Code** list (your personal list for a global install), select **Star Code**, then install it. Start a new conversation.

If a folder has no repository root and the CLI does not show its plugin list, run the following from the project's root. These commands register the list and install its plugin in the current CLI profile. Use a throwaway profile for a trial, and change an existing account or profile only when you mean to.

```sh
codex plugin marketplace add . --json
codex plugin list --available --json --marketplace star-code-local
codex plugin add star-code@star-code-local --json
codex plugin list --json
```

## Use it in Codex

The `AGENTS.md` section holds the full Code Privacy (first), Code Bounds and Plain English skill texts, also when installed with `--foundations-only`, so they apply from the first ordinary request. It also names the read-only commands for reading the saved project profile, the workflow status and the privacy check, for example `python3 -B ~/.codex/plugins/star-code/starcode.py --project . privacy gate` (`python3 -B plugins/star-code/starcode.py --project . privacy gate` for a per-project install).

The plugin's `hooks/hooks.json` adds session-start, agent-start, message, before-tool, permission and stop hooks once you approve them in **Review hooks** or **Settings > Hooks** ([HOOKS.md](../HOOKS.md)). Star Code installs no Git hooks. Check what guidance is active from the folder you work in: an existing `AGENTS.override.md`, more specific instructions or Codex's instruction size limit can change what the agent sees. The plugin on its own supplies skills only when asked for. [Instruction discovery and precedence](https://learn.chatgpt.com/docs/agent-configuration/agents-md)

In a new Codex project, describe what you want to make in your own words, or choose the plugin's **Start a project with Star Code** prompt or setup action. Cross-Code reuses known choices, asks only what is missing, and keeps your answers for that project without asking, saying so in one line. A one-off code question or fix goes ahead directly.

To call Star Code directly: in ChatGPT use the `@` picker; in the coding view pick the bundled skill in its picker, or ask in plain text, for example "Star Code explain the selected function." Use the command names in the package README; they are requests you type in the conversation. The CLI also has its own `/plugins` browser and `$` skill mentions. [Local plugin setup and onboarding](https://developers.openai.com/plugins/build/plugins) · [Skill invocation](https://learn.chatgpt.com/docs/build-skills)

The app-server offers a selectable question form to clients that support it. Cross-Code uses it when it is there and offers short text choices otherwise. Setting an onboarding skill connects the setup action to Cross-Code. [Question support](https://learn.chatgpt.com/docs/app-server) · [Plugin setup action](https://developers.openai.com/plugins/build/plugins)

## Ordinary chat, cloud Work and project instructions

Chat and Work support installed plugins, subject to workspace controls. OpenAI documents the repository plugin list for local Work and Codex specifically. For ordinary Chat and cloud Work, use a workspace installation if one is available, or the private project setup below. Installing on your computer alone does not make Star Code available in a cloud chat. [Plugins across surfaces](https://learn.chatgpt.com/docs/plugins) · [Workspace skill controls](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

1. In a private project, make the needed skill instructions available through your workspace's approved skills feature or as project sources. With the manual import, add as project sources all three foundation instructions (Code Privacy first, then Code Bounds and Plain English), Cross-Code and its project-profile playbook, and any specialist the task needs. Give each source a clear name. For `quality` or `status`, add the shared protocol and the relevant project records.
2. Open **Project settings → Instructions** and add the paragraph below to the existing instructions. Keep your existing project rules.
3. Start a new chat inside that project. To call Star Code directly, pick an available skill with `@`, or write "Star Code" and the command. For explain, give the actual code or selected lines. A chat without local tools needs you to supply the source and evidence; it cannot run the project profile, privacy scanner or evidence commands there.

> For every project request, including ordinary questions, first read and apply Star Code's Code Privacy instructions, then Code Bounds and Plain English from the installed skills or named project sources. Never publish personal information or secrets, default to an owner-verified pseudonym and privacy-safe noreply identity, redact sensitive values by default, and pause the affected project on any confirmed leak. When I describe a new software idea, start Cross-Code automatically. Reuse my goal and any known platform, experience or language preference. Ask only the missing choices, up to three, using available selection controls or short text choices. Skip onboarding for a one-off explanation, repair or maintenance request. Save my answers to project storage without asking and tell me in one line that you kept them. Verify a save by reading it back. If storage is unavailable, tell me the choices apply only in this conversation. Carry forward known privacy policy, approvals, scope and experience. Explain work in everyday language and preserve exact evidence when safe. If required instructions or source are missing, say what is missing. For “Star Code” followed by a command, use the matching specialist or shared workflow. Explain uses the user's actual code (with privacy redaction when needed) and is read-only. Use concise text choices if a selection control is unavailable.

Project instructions apply only inside the chosen ChatGPT project. Skills can also be installed one by one on eligible plans where upload is turned on. Account installation, calling Star Code from the full desktop interface, and replies to ordinary requests in Chat and Work still need checking in your own workspace. [Project instructions](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) · [Skill upload and eligibility](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

## Remove

In the plugin browser, select Star Code and **Uninstall plugin**. A workspace-managed install may need its administrator. If you used the CLI steps above, remove the plugin and your test list in the same CLI profile:

```sh
codex plugin remove star-code@star-code-local --json
codex plugin marketplace remove star-code-local --json
```

Then, from the unzipped release, remove Star Code's files. Leave out the folder name for a global install:

```sh
python3 -B install.py uninstall chatgpt demo
```

If you used the manual ChatGPT project setup, remove the instruction paragraph and only the project sources you added for Star Code. Removing the local files and removing a workspace installation are separate steps. Open a new conversation after removal. [Managing plugins](https://learn.chatgpt.com/docs/plugins)

## What has been checked

These are records from earlier releases. Live checks of 0.4's hooks in Codex are still to do; see the [0.4 known limitations](../CHANGELOG.md#known-limitations-and-unproven-areas).

### First-project onboarding in 0.1.0-beta.2

A signed-in Codex project chat received a new project idea with experience and language already given. It sent one built-in platform question through `request_user_input_async`. The tester answered in text, approved saving the choices, checked the project file and opened a new Codex chat, which remembered the goal, platform, experience and language. The protected window could not be inspected directly, so how the form looked was not seen. Onboarding in ordinary Chat and cloud Work still needs its own trial.

### 0.1.0-beta.1

The Codex CLI bundled with the macOS desktop app reported version `0.173.0-alpha.4.1`. In a new made-up folder and a throwaway profile, its plugin-list commands found Star Code, installed it with `enabled=true`, then removed the cached plugin. After the list was removed, a new filtered listing was empty.

The CLI diagnostic below builds the input for an ordinary request without contacting a model. Its input held the exact generated project instructions, including both complete foundation texts of that release, the read-only profile and status commands, all twelve commands and all ten namespaced skill descriptions. After the plugin was removed, a new input no longer listed any of the ten skills. The project instructions are separate files and stay until the installer removes them.

```sh
codex debug prompt-input 'What does this small function do?'
```

A typed skill mention reached this diagnostic as user text. Running a full skill, the built-in picker, how the question form looks, and a real model applying the instructions were not observed. With desktop services blocked, the isolated app-server's separate plugin-list request stopped with `Failed to synchronize managed preferences`. The CLI results above came from the bundled program's own plugin commands.

To repeat the offline test on macOS, set the program's path for this run. The test creates and removes its own made-up folder inside the unzipped release. The default test run skips this check unless you give the program's path.

```sh
STAR_CODE_CODEX_BINARY="$(command -v codex)" python3 -B -m unittest discover -s tests -p test_chatgpt_native.py -v
```

In a separate supervised desktop check, the window-control tool was refused access to the ChatGPT app. The bundled CLI recognized the existing signed-in session inside a restricted test environment, but an authenticated ordinary request stopped before reaching the model because the built-in app server could not start under those restrictions. The ordinary-request input and install evidence above come from the offline diagnostic, so that beta.1 trial did not see a live reply. The later signed-in Codex result above used a new project chat.
