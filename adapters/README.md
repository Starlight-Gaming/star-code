# Installation and compatibility

Select a guide for the surface you actually use. An enabled plugin, a discovered skill, a startup instruction in a captured prompt, and a real assistant following that instruction are four different observations.

| Launch environment | Project setup | Ordinary requests | Onboarding and invocation |
| --- | --- | --- | --- |
| [Google Antigravity](ANTIGRAVITY.md) | Local agent plugin with skills, rule and dispatcher | Project plugin rule | Selectable questions where available, text fallback. Use `/star-code start`. |
| [Claude Desktop](CLAUDE.md) | Local skills, project commands and rule in Code. Optional plugin ZIP for supported account surfaces | Project rule in local Code. Set project instructions on other surfaces | Use `/star-start` locally, namespaced commands in the imported plugin, or plain text. |
| [ChatGPT Desktop](CHATGPT.md) | Project marketplace and portable plugin in its coding integration. Manual project context for ordinary chat | Project instructions in Codex. Configure project instructions for Chat/Work as described in the guide | Describe your idea in the project. The plugin also supplies a start prompt and a setup skill. |
| [OpenCode](OPENCODE.md) | Project skills, prompt commands and startup instructions | Project instructions load through its native rules system | `/star-start` where custom commands are available. Selectable questions or text. |
| Portable manual import | `install.py install manual PROJECT` creates a project-local `star-code/` folder and guide | Add the generated foundation paragraph to persistent project instructions, or provide it at the start of each conversation | Describe your idea or say “Use Star Code start.” Supply Cross-Code and its needed references for onboarding. |

Each platform guide identifies the official documentation, the native and synthetic checks, and the operations that still require a live desktop session. Project-local installation can conflict with an existing instructions file. Preview first. The manual path lets you add only the foundation paragraph yourself while preserving existing instructions.

## First-project onboarding in 0.1.0-beta.2

Each signed-in trial started with the same ordinary request for a Python bird journal from someone who had never coded. Each app asked where the journal should run and reused the two choices already supplied. The tester chose a browser and explicitly allowed the project to remember those choices.

| Surface | What the tester observed |
| --- | --- |
| Antigravity App | The window showed the beginner welcome and selectable platform options. The tester selected Web and submitted the form. A fresh conversation recalled all four saved details. |
| Claude Desktop Code | The revised first question displayed the exact welcome, an introduction to explaining code, and clickable platform choices. The tester selected the browser option and submitted a separate save confirmation. A fresh conversation recalled all four saved details. |
| ChatGPT Desktop, Codex view | A signed-in chat successfully opened the native question request. The tester answered by text. A fresh chat recalled the goal, web platform, experience and Python. The protected desktop window prevented direct visual inspection. |
| OpenCode Desktop | The signed-in desktop service accepted the browser choice and separate save confirmation through native forms. The desktop window displayed both answered cards. A separate on-screen trial accepted a browser selection using radio buttons and Submit. A fresh session read the saved profile and recalled all four details. |

The choices appear after the first project idea. A quick code question can go straight to its answer. The four host guides document earlier checks of skill loading, command discovery and removal, plus limits for other surfaces such as cloud chat. The portable suite also checks dismissed or skipped questions, existing projects and project-local storage.

## Add an environment

1. Verify its documented skill discovery, startup instructions, commands, project scope and removal. Record which surface each feature belongs to. Check selectable questions, file reads, approvals, subprocesses, networking and worker support separately.
2. Create one module in `adapters/` implementing `render(bundle: pathlib.Path, *, include_onboarding: bool = True) -> dict[str, bytes]`. Return deterministic project-relative files with exact bytes. Rendering only reads the package. Use `adapters/common.py` for canonical sources and all three foundation instructions (`code-privacy` first, then `code-bounds` and `plain-english`, including in `--foundations-only` mode). Obtain the seventeen logical routes from `shared/commands.json`. Keep integration-only names inside the adapter and its guide.
3. Register the module in `adapters/registry.json`, add a guide and a synthetic format test, and update `package-files.json`. The project installer owns collisions, file receipts and removal. An account-side import or project-instructions edit is a separate action.
4. Test a fresh disposable project, an ordinary request without command syntax, a direct skill, onboarding, an explain request, then uninstall and start a fresh session. Record actual prompt input and user-visible behavior separately. If the host cannot guarantee default loading, disclose its limitation and provide manual instructions.

When several integrations share a directory, removing its creator before the other integration can leave an empty parent. A pending operation interrupted before it wrote an ownership record is preserved for inspection. The installer reports these cases rather than assuming an existing directory is disposable.
