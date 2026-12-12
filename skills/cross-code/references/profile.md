# Project profile guide

## Use what the person already told you

A request for “a small browser puzzle” supplies a project goal and web target. If the person has already named a language or said this is their first program, skip those questions too. Always inspect authorized project manifests first (`pyproject.toml`, `requirements.txt`, `setup.py`, `package.json`, `tsconfig.json`, `Cargo.toml`, `go.mod`, `Package.swift`, `CMakeLists.txt`, `meson.build`, `Makefile`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `*.csproj`/`*.sln`, `Gemfile`, `composer.json`). If a working stack is present, acknowledge it and skip language selection unless a real compatibility constraint requires discussion.

## Help choose a language

Connect each option to this project, deployment target, available tools, expected performance, maintenance and relevant licensing constraints. Check current authoritative support when a recommendation depends on changing capabilities. Explain concrete implications, including setup burden and what a second target would require. If you cannot confirm a critical dependency, leave it open.

For a small browser puzzle, JavaScript can run directly in the browser and offers a short route to the first playable round. Many mistakes surface during testing. TypeScript can flag some of those mistakes earlier, with a build step to turn the source into JavaScript. For a person making their first puzzle and wanting fewer setup steps, JavaScript is a reasonable starting choice. A different target, existing stack or strong preference can change that recommendation.

## Save and reuse a profile

Use the existing authorized project's profile mechanism. Include the inferred goal, target platforms, experience or skip, preferred explanation depth (`beginner-friendly`, `concise`, or `detailed`), selected language/toolchain or open shortlist, constraints, rationale and unresolved decisions. Store only relevant project information.

The portable interface provides a read-only `profile` helper returning saved choices as JSON (or `{}` for a fresh project). `start --form` previews missing questions and selectable options without saving. Once the core choices are answered, run `start` with them and `--save` without asking whether to remember them, then read back with `profile` before saying in one line that they were kept for this project. Changing one preference updates only that choice without restarting onboarding. Where persistence is unavailable, provide the concise profile in chat and state its session lifetime.

For the puzzle above, a roadmap might say the goal and target are settled, the current decision is the language, and next comes the rule for a valid move so a first playable round can be checked. A roadmap describes work and evidence still needed; it grants no new permission.

## Optional learning game for beginners

Once a project has at least one safe source file, beginners who want hands-on practice can opt into a brief, read-only guessing challenge (`starcode.py --project . learn --form`) based on a short real snippet from their own project. Keep it strictly optional, ungraded and easy to skip or stop at any time. Never interrupt onboarding or ordinary coding tasks with a quiz, and always keep direct read-only `/explain` available without detours.
