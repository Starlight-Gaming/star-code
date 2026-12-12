# Claude Code and Claude desktop

## What this is

This page explains how Star Code works in Claude Code (the terminal, the desktop app's Code tab and IDEs) and in Claude desktop's Chat and Cowork, and what has been checked so far. To install, follow [CLAUDE-INSTALL.md](../CLAUDE-INSTALL.md). Claude Code gets Star Code from its own folders. Chat and Cowork need the optional plugin archive uploaded to your account. What is available depends on your plan and your organization's settings, and some desktop versions combine Chat and Cowork in one conversation.

The official documentation was checked on December 3, 2026: [Plugin support by surface](https://claude.com/docs/plugins/platform-support) · [Desktop experience changes](https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude)

## Install

From the unzipped Star Code release, install globally, for every project you open in Claude Code (into `~/.claude`):

```sh
python3 -B install.py preview claude
python3 -B install.py install claude
```

To install into one project only, add an existing project folder in place of `PROJECT`:

```sh
python3 -B install.py install claude "PROJECT"
```

The installer writes eleven skills, nineteen commands (the seventeen Star Code commands plus `/always-allow` and `/autonomous-mode`), one always-on rule (which loads Code Privacy first, then Code Bounds and Plain English, also in `--foundations-only` mode), the hooks, and the optional plugin archive. `preview` lists every path. A file that belongs to something else stops the install; review any setup you made by hand before changing it.

## Claude Code, including the desktop Code tab

Open your project in a new Code session and describe what you want to make. Cross-Code reuses answers you already gave and offers the remaining choices in whatever form the app supports. It keeps your answers for that project without asking and says so in one line.

- **Start a project:** type `/` and pick `star-start`.
- **Privacy check:** run `/star-privacy` before committing, pushing or publishing, or run `python3 -B ~/.claude/starcode.py --project . privacy gate` (`python3 -B .claude/starcode.py --project . privacy gate` for a per-project install).
- **Assess the project, read-only:** `/starcode-pass`.
- **Explain code:** `/star-explain` with a file and line range.
- **Everything else:** the other local commands also start with `/star-`. Skills you can use on their own appear under their own names, such as `/code-privacy` or `/code-design`.

The always-on rule (`~/.claude/rules/star-code.md`, or `.claude/rules/star-code.md` for a per-project install) gives ordinary requests all three foundations, in order. Keep project instruction loading turned on. Desktop Code documents that it finds skills in these folders, and its engine loads rules with no path filter at startup. Claude Code's own permission checks still apply. [Desktop Code skills](https://code.claude.com/docs/en/desktop#use-skills) · [Project rules](https://code.claude.com/docs/en/memory#organize-rules-with-clauderules)

The installer also adds Star Code's hooks to `~/.claude/settings.json` (or `.claude/settings.json` for a per-project install) and a marked section to `CLAUDE.md`. Trust the folder when asked, and type `/hooks` to see them. Star Code asks only before sudo and pushes, and `/always-allow` stops it asking before pushes in that project ([HOOKS.md](../HOOKS.md)). Star Code installs no Git hooks.

## Chat and Cowork

1. Under **Customize → Plugins → Add → Upload plugin**, choose `star-code.zip` from `~/.claude/star-code-import/` (or `star-code-import/` in the project, for a per-project install). It holds the eleven skills and nineteen commands. Uploading adds the plugin to your signed-in account; installing on your computer alone does not change your account. [Install an account plugin](https://claude.com/docs/plugins/overview#find-and-add-a-plugin)
2. In Chat, add the contents of `project-instructions.txt`, from the same folder, to your project's instructions. In Cowork, add them to the chosen folder's instructions, or to the project instructions in the combined experience. Start a new conversation there. A plugin skill normally loads only when a request matches it, so these standing instructions matter for ordinary requests. [Project instructions](https://support.claude.com/en/articles/9519177-how-can-i-create-and-manage-projects) · [Cowork folder instructions](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork)
3. In Chat, type `/`, filter by `star-code`, and pick the skill or command. In Cowork, type `/star-code:start` or `/star-code:explain`. When Chat can't open a project file, attach or paste the exact code. If Chat can't save to the project, it keeps the profile in the conversation and tells you how long that lasts. [Use plugin commands](https://claude.com/docs/plugins/overview#use-a-plugin)

For onboarding, Claude Code documents multiple-choice questions. Where no question box is available, Star Code asks for short text answers instead. It uses the same three main questions, skips answers you already gave and accepts changed preferences. A plugin menu on its own is no evidence that a selectable onboarding question will appear. [Question tool](https://code.claude.com/docs/en/tools-reference#askuserquestion-tool-behavior)

The uploaded plugin carries its own `hooks/hooks.json`. Cowork loads plugin hooks; Chat does not.

## The standalone CLI

A separately installed `claude` command-line tool can open the same project and use the same skills and commands. An account plugin can sync into a signed-in Code session. An install made only in the CLI stays on that computer. Cloud and SSH sessions have their own file access and settings. [Installation and sync](https://claude.com/docs/plugins/platform-support#compare-installation-sync-and-admin-controls)

## Remove

To remove a global install, run `python3 -B install.py uninstall claude` from the unzipped release (add `"PROJECT"` for a per-project install), then open a new Code session. For an account upload, open the plugin under **Customize → Plugins**, choose **Remove**, and remove only the Star Code text you added to project or folder instructions. Removing the local install leaves unrelated files alone. [Remove an account plugin](https://claude.com/docs/plugins/overview#manage-installed-plugins)

## Version commands and copies placed by hand

`/star-update`, `/star-upgrade` and `/star-versions` work from the install receipt that `install.py` writes: `~/.star-code-install-claude.json` for a global install, or `.star-code-install-claude.json` in the project for a per-project install, which they use first when the project has one. A copy you placed by hand has no receipt. For such a copy the commands print "Star Code is not installed in this project yet", exit with code 1 and change nothing, so they cannot update it.

A copy placed by hand also needs its own path handling: the installer writes the paths in commands and the rule for the place it installs to, and does not rewrite them for another location. To update such a copy, place it again from a release whose size and SHA-256 checksum you have checked.

## What has been checked

These are records from earlier releases. Live checks of 0.4's hooks in Claude Code are still to do; see the [0.4 known limitations](../CHANGELOG.md#known-limitations-and-unproven-areas).

### First-project onboarding in 0.1.0-beta.2

In a signed-in desktop Code window, a project idea with experience and language already given opened one selectable platform question. The tester chose Web and explicitly allowed a save in the project. A new desktop conversation remembered the goal, platform, experience and language. The first form seen did not show the exact beginner welcome, so the adapter was changed to put the welcome in the question itself. In a new trial, the form showed the exact two sentences, then a short introduction to explaining code. The tester picked the browser option and confirmed the save separately.

### 0.1.0-beta.1

On December 3, 2026, the Claude Code engine managed by the desktop app (2.1.334) passed `claude plugin validate --strict` on the unzipped plugin archive and listed all ten skills and twelve commands of that release. A per-project install created 56 files. In a new local engine process, an ordinary request sent the substance of both foundations of that release to a made-up local model server. Each of the twelve project commands expanded to its intended instructions, and all twelve namespaced commands expanded when the engine loaded the unzipped archive with `--plugin-dir` for that session. Removal left the made-up project empty. In two new processes after removal, the ordinary request lacked the foundation text and the slash command lacked its expansion. The local server returned a fixed answer; it measured what instructions the engine sent, not how a model would respond.

The public plugin directory's separate check requires a license for submission and recommends an icon. A private upload and the local install have different requirements. [Plugin structure and directory requirements](https://claude.com/docs/plugins/build#write-the-manifest)

A supervised, signed-in desktop Code trial opened a separate made-up project. An ordinary request with no slash command returned the two selected source lines and correctly explained the subtraction and the zero floor. In a follow-up with no further file or tool access, the assistant named both foundations and described what they require. The desktop composer recognized `/star-start`; its preview used the three known choices, showed the welcome sentence and offered to explain code. The reply used a curly apostrophe, so exact-text tests use the portable implementation instead.

**Still not checked:** account upload, account sync and use in Chat and Cowork. The beta.2 question form was seen in desktop Code only. The installer cannot remove an account plugin, read your project through Chat, grant permissions in the app, or provide an operating-system sandbox. No connectors are installed. In the two files a global install shares with you, it changes only its own parts: its hook entries in `~/.claude/settings.json` and its marked section in `~/.claude/CLAUDE.md`.
