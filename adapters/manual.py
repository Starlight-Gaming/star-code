"""Portable import for environments with project files or a text conversation."""

from adapters.common import core_files, foundation_text, onboarding_text


def render(bundle, *, include_onboarding: bool = True):
    files = core_files(bundle, "star-code")
    opening = foundation_text("star-code/skills", bundle)
    onboarding = onboarding_text("star-code/skills") if include_onboarding else ""
    onboarding_section = f"\n{onboarding}" if onboarding else ""
    guide = f"""# Use Star Code in your project

Open your project with the environment you normally use. If it supports persistent project
instructions and you want Star Code active there, add the block below alongside your rules. If it only
accepts chat messages, paste the block at the start of each new chat. Its three foundations
(Code Privacy, Code Bounds and Plain English) are included in full, with Code Privacy first. Supply a named playbook when the task calls for it.

[Start a project](#start-a-project)

## Instructions to import

````markdown
{opening}{onboarding_section}
When the user asks for a Star Code command, look up its name in
`star-code/shared/commands.json`. Read the matching skill and the references it calls for.
For quality, status or starcode-pass, follow `star-code/shared/protocol.md`. Accept plain text choices
where selectable controls are unavailable.
````

## Start a project

Once you have imported the instructions, open a project conversation and describe your
idea. For example, “I'd like to build a garden journal. I've never coded, and I want to
use Python.” Star Code uses what you already told it and asks where the journal should
run. You can just reply in plain text. You never need to type a command to begin.

If you already saved your project choices, Star Code reuses them. For a small fix or an
explanation, ask directly. “Explain the selected function” goes straight to the code.
Keep sensitive selections inside the environment you approved.

To use a single skill, supply its `SKILL.md` and any referenced playbook it needs.
Give the host all three foundations (starting with Code Privacy) for the same privacy, scope and communication rules. When
the environment cannot read project files, attach only the approved instructions and
inputs needed for that request. A text-only session cannot independently inspect your
files, run checks, or persist your profile. Ask it to carry the confirmed choices in
the conversation, and bring them to the next session when needed.

From your project directory, try the portable command interface with Python 3. On Windows, type
`py -3` wherever these steps say `python3` (WINDOWS.md in the bundle has the rest):

```sh
python3 -B star-code/starcode.py --project . start 'A planner that runs as a web app' --experience never --language recommend
```

After you confirm the choices and agree to keep them here, the environment can run
`start` with those answers and `--save`. Read saved choices without changing them with
`python3 -B star-code/starcode.py --project . profile`. Without file access, carry your
confirmed choices in the conversation. The command interface supplies source material
and workflow records to your coding environment.
The environment handles the conversation, explanation and any authorized engineering work.

## Check and remove

Open a new project session and make an ordinary request. Confirm it applies all three
foundations (starting with Code Privacy), honors the current scope and explains the result clearly. Run a local read-only privacy check before committing or publishing with `python3 -B star-code/starcode.py --project . privacy gate`. A copied file
alone does not establish that the environment loaded it.

From the original bundle, run `python3 -B install.py uninstall manual PROJECT`, replacing
`PROJECT` with the project directory you used for installation. Remove only the Star Code
paragraphs you personally added to your host's project instructions. Your project work
and its saved profile are separate from the installed resource files.

## Check for updates or switch versions

Check the installed and latest compatible official version without changing files:

```sh
python3 -B star-code/starcode.py --project . update
```

Preview an upgrade (`upgrade`) or choose a compatible official version (`versions --select VERSION`),
then re-run with `--apply --preview-token TOKEN` only after approving the preview. Nothing auto-updates silently.
"""
    files["star-code/START.md"] = guide.encode("utf-8")
    return files
