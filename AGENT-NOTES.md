# Star Code: notes on each coding app

## What this is

These are research notes on how each coding app that Star Code supports loads settings, instructions, skills, plugins and hooks, and where each one falls short. They come from each app's official documents and issue trackers, researched on 2026-12-12, and each claim links its source. "Not confirmed" means no official source said it. The home folder is written `~`. Apps change quickly, so check a source again before relying on it.

## Contents

- [Summary](#summary)
- [How the installer tells the apps apart](#how-the-installer-tells-the-apps-apart)
- [1. Claude Code](#1-claude-code-cli-ide-extensions-desktop-code-tab)
- [2. Claude desktop app](#2-claude-desktop-app-chat-cowork-code-tab)
- [3. Codex](#3-codex-cli-ide-extension-desktop-app)
- [4. Google Antigravity](#4-google-antigravity-app-ide-cli-agy)
- [5. OpenCode](#5-opencode)
- [What Star Code 0.4 does with this](#what-star-code-04-does-with-this)
- [Open questions](#open-questions)

## Summary

- **Claude Code:** settings merge across user, project and local files, and a hook defined both in your settings and in a plugin runs twice. Hooks can ask, allow or deny. Star Code installs into `~/.claude` and takes old copies of its hooks out of your settings.
- **Claude desktop app:** the Code tab reads `~/.claude` like the terminal app. Chat and Cowork ignore `~/.claude` and need the plugin uploaded to your account.
- **Codex:** a hook cannot ask yet (an `ask` answer fails and the step goes ahead), changed hooks wait for your trust in Settings > Hooks, a symlink inside a plugin drops its hooks, and Windows hooks need absolute paths. Star Code's hooks load from its plugin only.
- **Google Antigravity:** hooks live in `~/.gemini/config/hooks.json` and plugins, and `force_ask` is needed for a question that always shows. Nobody documents `~/.gemini/config/config.json`, so Star Code never touches it.
- **OpenCode:** shell commands run without asking by default, the newer settings use V2 key names, and it also reads skills from `~/.claude/skills`.

## How the installer tells the apps apart

Each app sets its own environment variables for the commands it runs. `shared/detect.py` reads these; the names come from the open-source `is-ai-agent` and `detect-coding-agent` projects and the `@vercel/detect-agent` change history, checked against each app's own behaviour.

| App | Markers |
| --- | --- |
| Claude Code | `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_SESSION_ID` |
| Codex | `CODEX_THREAD_ID`, `CODEX_SANDBOX`, `CODEX_CI` |
| Google Antigravity | `ANTIGRAVITY_AGENT`, `ANTIGRAVITY_PROJECT_ID` |
| OpenCode | `OPENCODE`, `OPENCODE_PID`, `OPENCODE_BIN_PATH`, `OPENCODE_SERVER`, `OPENCODE_CLIENT` |

When no marker is set, or markers from more than one app are, the installer says so, and the setup recipe tells the agent to stop and ask rather than guess.

## 1. Claude Code (CLI, IDE extensions, desktop Code tab)

**Config and instructions**
- Settings: `~/.claude/settings.json` (user), `.claude/settings.json`, `.claude/settings.local.json`, plus managed settings. Precedence from highest: managed, `--settings`, local, project, user. List keys such as `permissions.allow` merge across files. On Windows `~` means `%USERPROFILE%`. `CLAUDE_CONFIG_DIR` moves the home files. [settings](https://code.claude.com/docs/en/settings)
- CLAUDE.md load order: managed (`/Library/Application Support/ClaudeCode/`, `/etc/claude-code/`, `C:\Program Files\ClaudeCode\`), then `~/.claude/CLAUDE.md`, then project, then `CLAUDE.local.md`. Block HTML comments are stripped before Claude sees them, so marker comments cost no context. `~/.claude/CLAUDE.md` does not stop a project `AGENTS.md` from loading. [memory](https://code.claude.com/docs/en/memory)

**Plugins and skills**
- Manifest `.claude-plugin/plugin.json` is optional; `name` is its only required field. Default folders are `skills/` and `hooks/hooks.json`. A `hooks` key in the manifest merges with `hooks/hooks.json`. Names starting `claude-` or `anthropic-` are rejected. A `CLAUDE.md` at the plugin root is not loaded. [plugin manifest](https://code.claude.com/docs/en/plugins-reference)
- Cache: `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/`. Records: `installed_plugins.json` and `known_marketplaces.json`. Plugins enabled on the claude.ai account sync in as `<name>@synced`. If two copies share a name, only one copy's hooks run. [plugin loading](https://code.claude.com/docs/en/plugins/loading)
- Skill locations: `~/.claude/skills/`, `.claude/skills/`, plugin `skills/`, and skills synced into `~/.claude/skills/synced/`. Plugin skills are namespaced. [skills](https://code.claude.com/docs/en/skills)

**Hooks**
- PreToolUse returns `permissionDecision`: `allow`, `deny`, `ask` or `defer`. "If you define the same handler in more than one settings file, it runs once. **A plugin's or skill's copy of the same handler stays separate.**" In other words, the same hook in user settings and in a plugin runs twice. [hooks](https://code.claude.com/docs/en/hooks)
- `disableAllHooks: true` turns off every hook except managed ones. Managed `allowManagedHooksOnly` blocks user, project and plugin hooks. `/hooks` only shows hooks; it can't change them. [hooks](https://code.claude.com/docs/en/hooks)
- On Windows, hooks run in Git Bash, or in PowerShell when Git Bash is missing. Quote `${CLAUDE_PLUGIN_ROOT}`. [hooks](https://code.claude.com/docs/en/hooks), [#78490](https://github.com/anthropics/claude-code/issues/78490)

**Permissions vs the sudo/push gate**
- Rules are checked in the order deny, then ask, then allow. A hook's `allow` can't override a deny or ask rule. A deny or ask rule matches any part of a compound command, for example `cd x && git push`. [permissions](https://code.claude.com/docs/en/permissions)
- `bypassPermissions` / `--dangerously-skip-permissions` still stops at explicit ask rules and deny rules. Allow rules have no effect in that mode. [permission modes](https://code.claude.com/docs/en/permission-modes)
- So a `Bash(git push *)` / `Bash(sudo *)` ask rule backs up the hook in every mode. Open bugs report hook or ask prompts being skipped under bypass ([#95741](https://github.com/anthropics/claude-code/issues/95741), [#103994](https://github.com/anthropics/claude-code/issues/103994)) and a hook `ask` turning into a silent deny in headless runs ([#95726](https://github.com/anthropics/claude-code/issues/95726)).
- `permissions.disableBypassPermissionsMode: "disable"` works in any scope. [permissions](https://code.claude.com/docs/en/permissions)

**Known bugs**
- Project-level PreToolUse hooks never fire, while user-level ones do: [#100008](https://github.com/anthropics/claude-code/issues/100008). A PreToolUse hook can run twice when Claude Code rewrites the input on Windows: [#111782](https://github.com/anthropics/claude-code/issues/111782).
- With `CLAUDE_CONFIG_DIR` set, starting in `~` loads `~/.claude/settings.json` as project settings: [#113711](https://github.com/anthropics/claude-code/issues/113711).

## 2. Claude desktop app (Chat, Cowork, Code tab)

- **Code tab (local sessions)** uses the same settings files as the CLI and loads `~/.claude/skills/`. Its exceptions: the settings `env` block doesn't override variables Desktop sets itself; Desktop doesn't read PowerShell profiles on Windows; bypass mode needs a toggle. [desktop](https://code.claude.com/docs/en/desktop), [settings](https://code.claude.com/docs/en/settings)
- Code-tab bugs: PostToolUse hooks never fire there ([#97977](https://github.com/anthropics/claude-code/issues/97977)); CLAUDE.md isn't loaded on a UNC path ([#98122](https://github.com/anthropics/claude-code/issues/98122)); Desktop sets `PYTHONDONTWRITEBYTECODE=1` for hook processes ([#109426](https://github.com/anthropics/claude-code/issues/109426)).
- **Cowork** takes skills, plugins and connectors from the claude.ai account, not from `~/.claude`. Cowork loads plugin hooks; Chat ignores hooks and agents. Neither will install a plugin that has a top-level `bin/` folder. [desktop](https://code.claude.com/docs/en/desktop), [platform support](https://claude.com/docs/plugins/platform-support.md), [Cowork plugins](https://claude.com/docs/cowork/guide/plugins.md)
- A plugin installed on the account also syncs into Claude Code. If Star Code is installed both on the account and locally under the same name, the local copy wins and the synced copy is reported as not loaded. [plugin loading](https://code.claude.com/docs/en/plugins/loading)
- Chat and Cowork instructions are global, project and organization instructions set in the app. No source confirms that Cowork reads `~/.claude/CLAUDE.md`. [Cowork tutorial](https://academy.claude.com/tutorials/customize-claude-cowork)
- Conclusion: install into `~/.claude` covers the Code tab. Chat and Cowork need an account plugin upload (zip, or a marketplace on GitHub), handled separately.

## 3. Codex (CLI, IDE extension, desktop app)

**Config and instructions**
- `~/.codex/config.toml` (or under `CODEX_HOME`). Project `.codex/config.toml` loads only in trusted projects. [config reference](https://learn.chatgpt.com/docs/config-file/config-reference.md)
- Global instructions: `$CODEX_HOME/AGENTS.override.md` wins over `AGENTS.md`; only the first non-empty one at that level is used. Files are joined from the repo root down to the current folder, with a 32 KiB total cap (`project_doc_max_bytes`). [AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- Skills: `$HOME/.agents/skills`, repo `.agents/skills`, `/etc/codex/skills`. Same-name skills are not merged; both can show. Frontmatter needs `name` and `description`. [skills](https://learn.chatgpt.com/docs/build-skills.md)

**Plugins**
- The current layout is a root `plugin.json`; `.codex-plugin/plugin.json` still works as a fallback. Plugin hooks default to `hooks/hooks.json`, or a `hooks` path set under `extensions.com.openai`. Plugin hooks are supported only for plugins installed manually in the desktop app. Cache: `~/.codex/plugins/cache/...`. Enable with `[plugins."name@market"] enabled = true`. Marketplace file: `~/.agents/plugins/marketplace.json`. [build plugins](https://developers.openai.com/codex/plugins/build.md)
- **Bug:** with a root `plugin.json`, hooks at `extensions.com.openai.hooks` are never loaded. The workaround is `.codex-plugin/plugin.json` with no root `plugin.json`. [#47925](https://github.com/openai/codex/issues/47925). A symlink inside a plugin silently drops all of its hooks. [#61741](https://github.com/openai/codex/issues/61741)

**Hooks**
- Files: `~/.codex/hooks.json`, or `[hooks]` in `config.toml`, and the same in project and system layers. Defining both in one layer loads both, with a warning. Matching hooks from every source run, so the same command registered twice can run twice. [hooks](https://learn.chatgpt.com/docs/hooks.md)
- **PreToolUse `ask` is "parsed but not supported yet"**: the hook run is marked failed and **the tool call continues**. Only `deny` (or exit code 2) and `allow` work. [hooks](https://learn.chatgpt.com/docs/hooks.md), [#28437](https://github.com/openai/codex/issues/28437)
- Trust: a new or changed hook (matched by hash, including a plugin's bundled script) is skipped until the user reviews it in `/hooks` or Settings > Hooks. Trust can lapse whenever the plugin cache is rebuilt. [hooks](https://learn.chatgpt.com/docs/hooks.md), [#63133](https://github.com/openai/codex/issues/63133)
- Windows: hooks run with an empty environment, so use absolute paths in `commandWindows` ([#66000](https://github.com/openai/codex/issues/66000)). The Settings > Hooks page can be empty or stuck loading ([#63142](https://github.com/openai/codex/issues/63142), [#43123](https://github.com/openai/codex/issues/43123)).

**Permissions**
- Rules: `~/.codex/rules/*.rules`, written as `prefix_rule(pattern=[...], decision="prompt"|"forbidden"|"allow")`. The strictest matching rule wins. A simple `&&` chain is split into parts; anything more complex is matched as one command. [rules](https://learn.chatgpt.com/docs/agent-configuration/rules.md)
- `approval_policy` (`on-request`, `never`, granular) and `sandbox_mode`; `--yolo` means no sandbox and no approvals. Not confirmed: whether `prompt` rules or hooks still apply under `never` or `--yolo`. [approvals](https://learn.chatgpt.com/docs/agent-approvals-security.md)

## 4. Google Antigravity (app, IDE, CLI `agy`)

- Global rules: `~/.gemini/GEMINI.md`, `~/.gemini/AGENTS.md`, `~/.gemini/config/{AGENTS,GEMINI}.md`, `~/.gemini/config/rules/*.md`. All rules add together. Each file is cut at 24,000 bytes, and global plus always-on rules share a 20k-token budget. [rules](https://antigravity.google/docs/rules.md). Not confirmed but likely: Gemini CLI reads `~/.gemini/GEMINI.md` too.
- Skills: `~/.gemini/config/skills/`. The CLI also reads `~/.gemini/skills/` and `~/.gemini/antigravity-cli/skills/`, which override all other locations. Plugins: `~/.gemini/config/plugins/<name>/plugin.json` (or `.antigravity-plugin/`). `~` is not expanded in manifests. [customization discovery](https://antigravity.google/docs/customization-discovery/), [plugins](https://antigravity.google/docs/plugins.md)
- Hooks: `~/.gemini/config/hooks.json`, `.agents/hooks.json`, and plugin hooks. Events: SessionStart, PreToolUse, PostToolUse, PreInvocation, PostInvocation, Stop. PreToolUse supports `ask` and `force_ask`; the shell tool is `run_command`. A `hooks` key in `~/.gemini/antigravity-cli/settings.json` is never loaded. [hooks](https://antigravity.google/docs/hooks.md), [settings](https://antigravity.google/docs/settings.md)
- Users report that plugin hooks fire only in the CLI, not in the IDE 2.x or the app; no official answer. [forum](https://discuss.ai.google.dev/t/do-antigravity-ide-2-0-actually-execute-plugin-hooks-pretooluse-posttooluse-or-is-that-cli-only-right-now/176814). On Windows, hooks flash a terminal window ([#2394](https://github.com/google-antigravity/antigravity-cli/issues/2394)).
- Permissions: CLI `permissions` allow/ask/deny live in `~/.gemini/antigravity-cli/settings.json`, checked deny, then ask, then allow. `--dangerously-skip-permissions` equals `always-proceed`. App presets: Request Review, Auto, Turbo (Turbo has no sandbox). [permissions](https://antigravity.google/docs/permissions/?tab=cli). Allow-listed commands still prompt: [#565](https://github.com/google-antigravity/antigravity-cli/issues/565).
- `~/.gemini/config/config.json`: none of the docs read describe it. Treat it as app-owned.

## 5. OpenCode

- Global instructions: `~/.config/opencode/AGENTS.md`. If that file is missing, OpenCode falls back to `~/.claude/CLAUDE.md`. `OPENCODE_DISABLE_CLAUDE_CODE_PROMPT=1` turns off the fallback. [rules](https://opencode.ai/docs/rules/)
- Config: `~/.config/opencode/opencode.json(c)`, project config, and system config (`/etc/opencode`, `/Library/Application Support/opencode`, `%ProgramData%\opencode`). The config schema is now V2: `permissions`/`shell` replace `permission`/`bash`. [config](https://opencode.ai/docs/config/), [permissions](https://opencode.ai/docs/permissions/)
- Skills are also read from `~/.claude/skills` and `~/.agents/skills`. Same skill ID: the source registered later wins. [skills](https://opencode.ai/docs/skills/)
- Plugins are JS/TS files in `~/.config/opencode/plugins/`, or listed in the config `plugins` array. Hook functions include `tool.execute.before` (throwing blocks the call) and `shell.env`. [plugins](https://opencode.ai/docs/plugins/), [v1 plugins](https://opencode.ai/v1/docs/plugins/). Running the Python script needs a small JS shim. Tools called through `batch` skip these hooks: [#5894](https://github.com/anomalyco/opencode/issues/5894).
- Permissions: the last matching rule wins. The base policy allows `*`, so shell commands run without asking by default. A V2 plugin's `ask` from `permission.evaluate` was ignored, while `deny` worked ([#47495](https://github.com/anomalyco/opencode/issues/47495)); an `ask` rule once ran without asking ([#45932](https://github.com/anomalyco/opencode/issues/45932)). Plugins can load twice when a worktree is nested in its own repo ([#54086](https://github.com/anomalyco/opencode/issues/54086)).

## What Star Code 0.4 does with this

The clean install backs every file up before it changes it, edits only what it can tie to Star Code or to the overlapping tools it lists, and keeps everything else in your files.

- **Claude Code and the Code tab:** removes old Star Code skill, command and hook copies, `disableAllHooks`, and permission rules for `sudo` or `git push` (an allow rule skips Star Code's question, an ask rule asks a second time, a deny rule blocks a push you said yes to). Other rules stay. It never touches managed settings or `~/.claude.json`.
- **Claude Chat and Cowork:** nothing on disk. The install writes the plugin archive to `~/.claude/star-code-import/` for you to upload.
- **Codex:** removes hook entries an earlier Star Code added to `~/.codex/hooks.json` and old skill copies. Its plugin manifest points to its own hook file. Because a Codex hook cannot ask, sudo and pushes that pass the privacy check are left to Codex's own approval settings. After an install or update, trust the hooks again in Settings > Hooks. Never start Codex with a flag that skips hook trust.
- **Google Antigravity:** removes old Star Code entries in `~/.gemini/config/hooks.json` and old copies across its skill and plugin folders, answers `force_ask` before sudo and pushes, and never reads or changes `~/.gemini/config/config.json`.
- **OpenCode:** removes an old Star Code plugin and `permission.bash` rules for `sudo` or `git push`, and keeps your other rules.

## Open questions

- **Codex plugin hook path.** Issue [#47925](https://github.com/openai/codex/issues/47925) reports that hooks set at `extensions.com.openai.hooks` next to a root `plugin.json` are never loaded. A test on a Mac with Codex 0.177.3 found Star Code's hooks did load from that path. Star Code uses it, and the Codex self-test asks the real Codex app which hooks it loaded, so a difference shows up there.
- **Antigravity hooks outside the CLI.** Users report plugin hooks firing only in the command-line app; there is no official answer yet.
- **Codex under `--yolo` or `never`.** No source says whether rules or hooks still apply in those modes.
