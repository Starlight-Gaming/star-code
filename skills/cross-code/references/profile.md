# Project profile guide

## Use what the person already told you

A request for “a small browser puzzle” supplies a project goal and web target. If the person has already named a language or said this is their first program, skip those questions too. If they want to stay with an existing language, use it unless a consequential incompatibility needs discussion. A project that already builds and runs has useful evidence about its stack. Inspect only authorized project materials.

## Help choose a language

Connect each option to this project, deployment target, available tools, expected performance, maintenance and relevant licensing constraints. Check current authoritative support when a recommendation depends on changing capabilities. Explain concrete implications, including setup burden and what a second target would require. If you cannot confirm a critical dependency, leave it open.

For a small browser puzzle, JavaScript can run directly in the browser and offers a short route to the first playable round. Many mistakes surface during testing. TypeScript can flag some of those mistakes earlier, with a build step to turn the source into JavaScript. For a person making their first puzzle and wanting fewer setup steps, JavaScript is a reasonable starting choice. A different target, existing stack or strong preference can change that recommendation.

## Save and reuse a profile

Use the existing authorized project's profile mechanism. Include the inferred goal, target platforms, experience or skip, preferred explanation depth, selected language/toolchain or open shortlist, constraints, rationale and unresolved decisions. Store only relevant project information. The portable interface provides a read-only `profile` helper. It returns a JSON object of saved choices and an empty object for a fresh project. `start --form` returns the current choices and only the missing questions, each with its field, prompt and selectable options. It previews the form without saving. A host can also construct the same form directly from this skill. After permission to persist, use `start` with the confirmed choices and `--save`. Read the saved values back before claiming success. Reuse those answers next time. A change to one preference does not restart onboarding. Where persistence is unavailable, give the person the concise profile to reuse and state its current lifetime.

For the puzzle above, a roadmap might say the goal and target are settled, the current decision is the language, and next comes the rule for a valid move so a first playable round can be checked. A roadmap describes work and evidence the team still needs. It grants no new permission.
