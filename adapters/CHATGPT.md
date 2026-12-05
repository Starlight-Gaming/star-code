# ChatGPT desktop

Checked against the official documentation on 2026-12-03. The new desktop app offers Chat, Work, and a separate Codex view. Access depends on account and workspace settings. The classic desktop app has a different feature set. [Desktop app overview](https://help.openai.com/en/articles/20001276-moving-to-the-new-chatgpt-desktop-app)

## Local Work and Codex

From the unpacked beta, preview the files, then install in an existing project folder that you have permission to change.

```sh
python3 -B install.py preview chatgpt demo
python3 -B install.py install chatgpt demo
```

The adapter creates a project marketplace in `.agents/plugins/marketplace.json`, the plugin in `plugins/star-code`, and guidance in `AGENTS.md`. A name conflict stops the installation. For an established project with existing guidance or a marketplace, stage the adapter in an empty folder first. With the project owner's permission, copy the plugin folder, add its catalog entry to the existing marketplace, and incorporate the guidance into the effective project instructions. Manually merged entries require manual removal.

Open the project in local Work or Codex. Restart the desktop app when convenient to refresh the local catalog. In **Plugins**, select the **Star Code** marketplace, select **Star Code**, then install it. Start a new conversation. Plugin setup points to Cross-Code. In ChatGPT use the `@` picker. In the coding view select the bundled skill in its picker, or ask in plain text, for example “Star Code explain the selected function.” Use the logical command names in the package README. They are conversation requests. The CLI also offers its own `/plugins` browser and `$` skill mentions. [Local plugin setup and onboarding](https://developers.openai.com/plugins/build/plugins) · [Skill invocation](https://learn.chatgpt.com/docs/build-skills)

If a folder has no repository root and the CLI does not list its marketplace, run the following from the staged project's root. These commands register the local catalog and install its plugin in the current CLI profile. Use a disposable profile for a trial. Make an existing account or profile change only when authorized.

```sh
codex plugin marketplace add . --json
codex plugin list --available --json --marketplace star-code-local
codex plugin add star-code@star-code-local --json
codex plugin list --json
```

In Codex, the generated project instructions contain the Code Privacy (first), Code Bounds and Plain English skill bodies—including when installed with `--foundations-only`—and apply them from the first ordinary request. They also identify the read-only commands for retrieving the authorized project profile, workflow status and local privacy gate (`python3 -B plugins/star-code/starcode.py --project . privacy gate`). Star Code installs no automatic host or Git hooks; check the active guidance from the intended directory. An existing `AGENTS.override.md`, more-specific instructions, or the configured instruction size limit can affect what the agent sees. The installed plugin alone supplies skills on demand. [Instruction discovery and precedence](https://learn.chatgpt.com/docs/agent-configuration/agents-md)

In a new Codex project, describe what you want to make in your own words, or choose the plugin's **Start a project with Star Code** prompt or setup action. Cross-Code reuses known choices, asks only what is missing, and asks permission before saving a project profile. A one-off code question or repair proceeds directly.

The app-server exposes a selectable question mechanism to supporting clients. Cross-Code uses it when available and offers short text choices otherwise. Setting an onboarding skill wires the setup action to Cross-Code. [Question support](https://learn.chatgpt.com/docs/app-server) · [Plugin setup action](https://developers.openai.com/plugins/build/plugins)

## Chat, cloud Work and project instructions

Chat and Work support installed plugins subject to workspace controls. OpenAI documents the repo marketplace specifically for local Work and Codex. Ordinary Chat and cloud Work should use an available workspace installation or the private project setup below. A local filesystem install alone does not establish availability in a cloud chat. [Plugins across surfaces](https://learn.chatgpt.com/docs/plugins) · [Workspace skill controls](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

1. In a private project, make the required skill instructions available using the workspace's authorized skills interface or project sources. With manual import, supply all three foundation instructions (Code Privacy first, then Code Bounds and Plain English), Cross-Code and its project-profile playbook, plus any specialist needed for the task as project sources. Give each source a distinct descriptive name. For quality or status supply the shared protocol and the relevant project records.
2. Open **Project settings → Instructions** and add the paragraph below to the existing instructions. Preserve existing project rules.
3. Start a fresh chat inside that project. For explicit use select an available skill with `@`, or write “Star Code” and the logical command. Provide the actual code or selected lines for explain. A chat without authorized local tools needs the relevant source and evidence from the user. It cannot run the project-local profile, privacy scanner or evidence command there.

> For every project request, including ordinary questions, first read and apply Star Code's Code Privacy instructions, then Code Bounds and Plain English from the installed skills or named project sources. Never publish personal information or secrets, default to an owner-verified pseudonym and privacy-safe noreply identity, redact sensitive values by default, and pause the affected project on any confirmed leak. When I describe a new software idea, start Cross-Code automatically. Reuse my goal and any known platform, experience or language preference. Ask only the missing choices, up to three, using available selection controls or short text choices. Skip onboarding for a one-off explanation, repair or maintenance request. Ask before saving confirmed preferences to project storage. Verify a save by reading it back. If storage or permission is unavailable, tell me the choices apply only in this conversation. Carry forward known privacy policy, approvals, scope and experience. Explain work in everyday language and preserve exact evidence when safe. If required instructions or source are missing, say what is missing. For “Star Code” followed by a command, use the matching specialist or shared workflow. Explain uses the user's actual code (with privacy redaction when needed) and is read-only. Use concise text choices if a selection control is unavailable.

Project instructions apply inside the selected ChatGPT project. Skills can also be installed individually on eligible plans where upload is enabled. Account installation, full desktop UI invocation and responses to ordinary requests in Chat/Work require verification in the chosen workspace. [Project instructions](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) · [Skill upload and eligibility](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

## Removal

In the plugin browser, select Star Code and **Uninstall plugin**. A workspace-managed install may require its administrator. If you used the CLI steps above, remove the plugin and your test catalog in the same CLI profile.

```sh
codex plugin remove star-code@star-code-local --json
codex plugin marketplace remove star-code-local --json
```

Then from the unpacked beta remove its unchanged project files.

```sh
python3 -B install.py uninstall chatgpt demo
```

If using the manual ChatGPT project setup, remove the guidance paragraph and only the project sources you added for Star Code. Removing the local folder and removing a workspace installation are separate operations. Open a new conversation after removal. [Managing plugins](https://learn.chatgpt.com/docs/plugins)

## First-project onboarding in beta.2

A signed-in Codex project chat received a new project idea with experience and language already supplied. It submitted one native platform question through `request_user_input_async`. The tester replied in text, approved saving the choices, verified the project file, and opened a fresh Codex chat. It recalled the goal, platform, experience and language. The protected window prevented direct inspection of how its form looked. Ordinary Chat and cloud Work onboarding still require a separate trial.

## Beta.1 verification

The macOS desktop-bundled Codex CLI reported version `0.173.0-alpha.4.1`. In a fresh synthetic folder and disposable profile, its local marketplace commands discovered Star Code, installed it with `enabled=true`, then removed the cached plugin. After the catalog was removed, a fresh filtered listing was empty.

The CLI diagnostic below assembled the input for an ordinary request without contacting a model. Its input contained the exact generated project instructions, including both complete foundation bodies, the read-only profile and status commands, all twelve routes and all ten namespaced skill descriptions. After plugin removal, a new input no longer listed any of the ten skills. The project instructions are separate files and remain until the project installer removes them.

```sh
codex debug prompt-input 'What does this small function do?'
```

A typed skill mention reached this diagnostic as user text. Full skill execution, the native picker, dialog presentation, and an actual model applying the instructions were not observed. The isolated app-server's separate plugin-list request stopped with `Failed to synchronize managed preferences` while desktop services were denied. The local CLI results above came from the bundled executable's plugin commands.

To replay the offline native test on macOS, set the binary path for this invocation. The test creates and removes its own synthetic folder under the unpacked beta. The default suite skips this check without an explicit binary.

```sh
STAR_CODE_CODEX_BINARY="$(command -v codex)" python3 -B -m unittest discover -s tests -p test_chatgpt_native.py -v
```


In a separate supervised desktop check, the window-control tool refused access to the ChatGPT app. The bundled CLI recognized the existing signed-in session inside a restricted test environment. An authenticated ordinary request stopped before model execution because the in-process app server could not initialize within those restrictions. The ordinary-request input and installation evidence above comes from the offline native diagnostic. That beta.1 trial did not observe a live reply. The later signed-in Codex result above used a fresh project chat.
