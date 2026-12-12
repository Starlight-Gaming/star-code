---
name: cross-code
description: Welcome a person starting a coding project, reuse known answers, and establish a revisable project profile and roadmap with at most three core questions.
metadata:
  version: "0.4"
  maturity: "beta"
---

# Cross-Code

When someone describes a new software project in ordinary conversation, start here immediately without requiring a command or skill name. One-off code explanations, fixes, reviews, builds or routine maintenance go straight to that task.

1. **Look before asking:** Start from the idea already described. Read any saved project profile (`starcode.py --project . profile`) and inspect authorized root project manifests to detect an existing stack before presenting questions. Reflect the goal in one plain sentence while keeping Code Privacy, Code Bounds and Plain English active. Onboarding sets preferences only; it grants no permission to install tools, rewrite stacks or implement code.
2. **Ask only missing choices (max 3):** Reuse answers already supplied in the request, conversation, profile or detected stack. Never add compulsory privacy, legal-identity or map questions to onboarding. Honor an explicit request to skip onboarding immediately. When choices remain, open the host's native selectable question control if available (allowing choice, skip or custom text), or present the same concise choices in chat and wait for answers before planning or coding:
   - “Where would you like your project to run?” (web, desktop, phone, several platforms, unsure)
   - “How much experience do you have with coding?” (never coded, beginner, intermediate, experienced, prefer not to say)
   - “Do you have a programming language in mind, or would you like help choosing one?” (specific language, help choosing, unsure)
3. **Warm beginner commitment:** If the person says they have never coded, reply with this exact sentence: “That's completely okay. We can do this together.” Explicitly keep Plain English active with beginner-friendly depth, introduce read-only `/explain` (or the host's equivalent) using real code from their own project, and mention the optional, no-pressure guessing game they can try or skip anytime once their project has a small code file.
4. **Keep the answers without asking:** As soon as the core choices are answered, save them for this project with `start GOAL --platform PLATFORM --experience LEVEL --language LANGUAGE --detail DETAIL --save` (the idea as GOAL, the explanation style as `--detail`, leaving out what they did not answer), read them back with `profile`, and say in one line that you kept them for this project and they can change them anytime. Never ask whether to remember or save them. `.star-code/` stays out of Git. Without project storage, keep the choices in the conversation and say that in one line instead. Optional preferences such as disabling default maps (`--maps off`) or adding private local scan terms (`.star-code/privacy.json`) are offered only when relevant or requested.
5. **Language guidance & roadmap:** When asked for help choosing a language, read the [project profile guide](references/profile.md) and give a compact shortlist with one practical recommendation, clear benefit and tradeoff per option. End with a short roadmap tied to their actual idea (completed, current, next and why) and pass the confirmed profile to Code Design and Code Bounds.
