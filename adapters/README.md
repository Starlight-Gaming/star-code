# Setups and what has been checked

## What this is

This page lists Star Code's setup for each coding agent (each one is called an **adapter**), how each one loads Star Code, and what has and hasn't been checked in a real session. To install, use the install guide for your coding agent: [Claude Code](../CLAUDE-INSTALL.md), [Codex](../CHATGPT-INSTALL.md), [Google Antigravity](../ANTIGRAVITY-INSTALL.md) or [OpenCode](../OPENCODE-INSTALL.md). This page is the background: how each setup works and the evidence behind it.

Keep four things apart when you check a setup: a plugin being turned on, a skill being found, a startup instruction appearing in the prompt the coding agent sends, and a real assistant following that instruction. Each is a separate observation.

## The setups

| Coding agent | What gets installed | How ordinary requests get Star Code's rules | Starting a project and running commands |
| --- | --- | --- | --- |
| [Google Antigravity](ANTIGRAVITY.md) | A plugin with skills, a rules file, a command router and hooks | The plugin's always-on rules file | Selectable questions where Antigravity offers them, otherwise text. Use `/star-code start`. |
| [Claude Code and Claude desktop](CLAUDE.md) | Skills, commands, an always-on rule and hooks. An optional plugin archive for Claude desktop's Chat and Cowork | The always-on rule in Claude Code. Project instructions you add yourself in Chat and Cowork | `/star-start` in Claude Code, `/star-code:start` in the uploaded plugin, or plain text. |
| [ChatGPT desktop and Codex](CHATGPT.md) | A plugin with skills and hooks, listed in your plugin list, and a section in `AGENTS.md`. Project instructions you add yourself for ordinary ChatGPT chat | The `AGENTS.md` section in Codex. Project instructions in ChatGPT, as the guide describes | Describe your idea in the project. The plugin also has a start prompt and a setup skill. |
| [OpenCode](OPENCODE.md) | Skills, commands, a hook plugin and a section in `AGENTS.md` | The `AGENTS.md` section, through OpenCode's own rules | `/star-start` where custom commands are available. Selectable questions or text. |
| Manual import, for any other app | `install.py install manual PROJECT` creates a `star-code/` folder and a guide in the project | Add the generated foundation paragraph to your app's project instructions, or paste it at the start of each conversation | Describe your idea, or say "Use Star Code start." Supply Cross-Code and the references it needs for onboarding. |

Every setup in this table except the manual import makes a **global install** by default (into that coding agent's folders in your home folder, for every project), or a **per-project install** when you name a project folder. Each guide has the details.

Each guide names the official documentation it was checked against, the checks run with the real app and with made-up data, and what still needs a live desktop session. Run `install.py preview` first: it lists every file before anything is written. Where an instruction file already exists, Star Code adds a marked section and leaves the rest alone. The manual setup lets you add only the foundation paragraph yourself.

## First-project onboarding, checked in 0.1.0-beta.2

Each signed-in trial started with the same ordinary request: a Python bird journal, from someone who had never coded. Each app asked where the journal should run and reused the two choices already given. The tester chose a browser and explicitly allowed the project to remember those choices.

| Coding agent | What the tester saw |
| --- | --- |
| Antigravity app | The beginner welcome and selectable platform options. The tester picked Web and submitted the form. A new conversation remembered all four saved details. |
| Claude desktop, Code tab | The revised first question showed the exact welcome, an introduction to explaining code, and clickable platform choices. The tester picked the browser option and confirmed the save separately. A new conversation remembered all four saved details. |
| ChatGPT desktop, Codex view | A signed-in chat opened the built-in question form. The tester answered in text. A new chat remembered the goal, web platform, experience and Python. The protected desktop window could not be inspected directly. |
| OpenCode desktop | The signed-in desktop service accepted the browser choice and a separate save confirmation through its built-in forms. The desktop window showed both answered cards. A separate on-screen trial accepted a browser choice with radio buttons and Submit. A new session read the saved profile and remembered all four details. |

The choices appear after the first project idea. A quick code question goes straight to its answer. The four guides also describe earlier checks of skill loading, command discovery and removal, and the limits on other surfaces such as cloud chat. The portable tests also cover dismissed or skipped questions, existing projects and saving inside the project.

## Add a new coding agent

1. Check its documented skill discovery, startup instructions, commands, project scope and removal. Record which part of the app each feature belongs to. Check selectable questions, file reads, approvals, running programs, networking and helper agents separately.
2. Create one module in `adapters/` with `render(bundle: pathlib.Path, *, include_onboarding: bool = True) -> dict[str, bytes]`. It returns the same files, byte for byte, every time, with paths relative to the install folder. Rendering only reads the package. Use `adapters/common.py` for the shared sources and all three foundation instructions (`code-privacy` first, then `code-bounds` and `plain-english`, also in `--foundations-only` mode). Take the seventeen commands from `shared/commands.json`. Keep names that only this coding agent uses inside the adapter and its guide.
3. Register the module in `adapters/registry.json`, add a guide and a format test that uses made-up data, and update `package-files.json`. The installer handles collisions, file receipts and removal. Uploading to an account, or editing an app's project instructions, is a separate step.
4. Test in a new throwaway project: an ordinary request without command syntax, a direct skill, onboarding, an explain request, then uninstall and start a new session. Record what was actually sent to the model and what the user saw, separately. If the app cannot be relied on to load Star Code by default, say so and give manual instructions.

When two setups share a folder, removing the one that created it first can leave an empty parent folder. An install interrupted before it wrote its ownership record is kept for you to inspect. The installer reports these cases instead of assuming a folder is safe to delete.
