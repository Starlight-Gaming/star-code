# Claude Desktop

Integration sources checked December 3, 2026. Choose project-local installation for a local Code session. For Chat or Cowork, use the optional account upload. Availability depends on the plan and organization controls. Some desktop versions combine Chat and Cowork in one conversation. [Plugin support by surface](https://claude.com/docs/plugins/platform-support) · [Desktop experience changes](https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude)

## Prepare in a project you selected

From the extracted Star Code bundle, replace `PROJECT` with an existing project folder.

```sh
python3 -B install.py preview claude "PROJECT"
python3 -B install.py install claude "PROJECT"
```

The installer writes eleven local skills, seventeen commands, one standing instruction (loading Code Privacy first, then Code Bounds and Plain English—including in `--foundations-only` mode) and the optional upload archive. The preview lists every path. A collision stops installation. Keep existing files and review any manual integration before changing them.

## Desktop Code, local session

Open the selected project in a fresh local Code session and describe what you want to make. Cross-Code reuses answers already supplied and offers the remaining choices in the available form. It asks before saving a project profile. To start from the menu, type `/` and select `star-start`. Run `/star-privacy` (or `python3 -B .claude/starcode.py --project . privacy gate`) before committing, pushing or publishing, or `/starcode-pass` for a strictly read-only project assessment. For a one-off explanation, enter `/star-explain` with a file and line range. The other sixteen local commands use the `/star-` prefix. Independently usable skills appear under their canonical names, such as `/code-privacy` or `/code-design`. The project rule at `.claude/rules/star-code.md` supplies all three foundations in order on ordinary requests. Keep project instruction loading enabled for this route. Desktop Code documents project skill discovery, and its coding engine loads rules with no path filter at startup. Existing host permission checks still apply, and Star Code installs no automatic Git or host hooks. [Desktop Code skills](https://code.claude.com/docs/en/desktop#use-skills) · [Project rules](https://code.claude.com/docs/en/memory#organize-rules-with-clauderules)

## Chat and Cowork

1. Under **Customize → Plugins → Add → Upload plugin**, choose `star-code-import/star-code.zip` from the selected project. It contains the eleven skills and seventeen commands. Upload adds the plugin to the signed-in account. Local installation alone leaves that account untouched. [Install an account plugin](https://claude.com/docs/plugins/overview#find-and-add-a-plugin)
2. In Chat, add the contents of `star-code-import/project-instructions.txt` to the project instructions. In Cowork, add them to the chosen folder's instructions, or to the project instructions in the unified experience. Start a new conversation in that project or folder. A plugin skill normally loads when a request matches it, so the standing instruction matters for ordinary requests. [Project instructions](https://support.claude.com/en/articles/9519177-how-can-i-create-and-manage-projects) · [Cowork folder instructions](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork)
3. In Chat, type `/`, filter by `star-code`, and select the skill or command. In Cowork, enter `/star-code:start` or `/star-code:explain`. Attach or select the exact code when Chat lacks access to a project file. If writable project storage is unavailable, carry the profile in the conversation and tell the user how long it will last. [Use plugin commands](https://claude.com/docs/plugins/overview#use-a-plugin)

For onboarding, Claude Code documents multiple-choice questions. The adapter asks for short text choices whenever an interactive question control is unavailable. It uses the same three core questions, skips supplied answers and accepts revised preferences. A plugin menu alone supplies no evidence of a selectable onboarding dialog. [Question tool](https://code.claude.com/docs/en/tools-reference#askuserquestion-tool-behavior)

## Standalone CLI and removal

A separately installed `claude` CLI can open the same local project and use its project skills and commands. An account plugin can sync into a signed-in Code session. An installation performed only in the CLI stays on that machine. Cloud and SSH sessions have separate file access and settings. [Installation and sync](https://claude.com/docs/plugins/platform-support#compare-installation-sync-and-admin-controls)

To remove the local projection, run `python3 -B install.py uninstall claude "PROJECT"` from the extracted bundle. Open a fresh Code session. For an account upload, open the installed plugin under **Customize → Plugins**, choose **Remove**, and remove only the Star Code text you added to project or folder instructions. Local removal preserves unrelated files. [Remove an account plugin](https://claude.com/docs/plugins/overview#manage-installed-plugins)

## Version commands and hand-placed copies

`/star-update`, `/star-upgrade` and `/star-versions` act on the signed receipt that `install.py` writes in the selected project (`.star-code-install-claude.json`). A copy placed by hand has no receipt, for example one shared by every project under a user-level `~/.claude` folder. For such a copy the commands print "Star Code is not installed in this project yet", exit 1 and change nothing, so they cannot update it. Checked by running `update`, `versions` and `upgrade` against an empty folder.

A hand-placed copy also needs its own path handling. The rendered commands and rule file use project-relative `.claude/...` paths, and the installer does not rewrite them for another location. To update such a copy, repeat its placement from a release whose size and SHA-256 you have checked.

## First-project onboarding in beta.2

In a signed-in Desktop Code window, a project idea with experience and language already supplied opened one selectable platform group. The tester chose Web and explicitly permitted a project-local save. A fresh desktop conversation recalled the goal, platform, experience and language. The initial observed form did not display the exact beginner welcome. The revised adapter put the welcome in the question itself. In a fresh trial, the form displayed the exact two sentences followed by a short introduction to explaining code. The tester selected the browser option and submitted the separate save confirmation.

## Beta.1 verification

On December 3, 2026 the Desktop-managed Claude Code engine 2.1.334 passed `claude plugin validate --strict` on the extracted upload archive and listed all ten skills and twelve commands. A project-local install created 56 files. In a new local engine process, an ordinary request sent substantive instructions from both foundations to a synthetic loopback provider. Each of the twelve project commands expanded to its intended instructions. All twelve namespaced commands also expanded when the engine loaded the extracted account archive with `--plugin-dir` for that session. Matching removal left the synthetic project empty. In two new processes the ordinary request lacked the foundation text and the slash request lacked the expansion. The local provider returned a fixed acknowledgement. It measured what instructions the engine submitted.

The public directory's separate diagnostic requires a license for submission and recommends an icon. Private upload and the project-local route have different requirements. [Plugin structure and directory requirements](https://claude.com/docs/plugins/build#write-the-manifest)

A supervised signed-in Desktop Code trial opened a separate local synthetic project. An ordinary request without a slash command returned the two selected source lines and correctly explained subtraction and the zero floor. In a follow-up without further file or tool access, the assistant named both foundational instructions and described their requirements. The desktop composer recognized `/star-start`. Its preview used the three known choices, showed the welcoming sentence and offered code explanation. The rendered response used a typographic apostrophe. Literal-output testing uses the portable implementation.

Account upload, account sync and use in the Chat/Cowork surface remain unverified. The observed beta.2 question form belonged to Desktop Code. The generic installer cannot remove an account plugin, read a user's project through Chat, grant host permissions, or enforce an operating-system sandbox. No hooks, connectors or global settings are installed.
