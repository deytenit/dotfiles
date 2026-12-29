---
name: author
description: Use when creating or editing reusable skills or agent instructions, evaluating a proposed instruction diff, or testing skill selection and behavior, including --test.
---

# Write and test a skill

Identify the target source, current version, requested outcome and allowed
writes. Resolve installed links to their source before comparing versions.
Keep the caller's profile or resolve it via `../_shared/profiles.py` as in
[setup](../setup/SKILL.md). Universal skills also work without a profile.
Follow the [agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md).

## Choose the authorized action

- **Explicit creation or edit.** Make the requested local change first.
  Preserve unrelated text. Read it back, inspect the diff and run the checks
  below. A failing baseline is unnecessary for a user-directed change.
- **Test only.** On `--test` or a request to check behavior, exercise the
  specified version without editing the source. When combined with an
  explicit edit, test the revised version.
- **Proposed improvement.** For your own idea or a diff from `learn`,
  define the failure and reproduce it on the unchanged version first.
  For a new skill, test the existing catalog without it. If the behavior
  already passes, stop. If the fixture fails, correct it and repeat the
  baseline.
  After a confirmed failure, change only an isolated copy. Test the exact
  diff and show it with the evidence. Leave adoption to the user. Recheck
  the source version before applying an accepted diff. Revisit a rejected
  suggestion only with new evidence.

A request to test a proposed diff follows the proposal path. An edit or
successful test grants no permission to install, publish or send anything.

## Choose the smallest useful form

Keep project conventions in project instructions. Automate deterministic
checks where a reliable tool exists. For a reusable skill, give its directory
and `name` the same lowercase action word. Keep only `name` and `description` in
frontmatter. Start with “Use when” and name the observable triggers for each
branch. Put the procedure in the body.

| Need | Form |
| --- | --- |
| Missing output | Name the required fields in order |
| Wrong branch | Give an observable condition and the action on each side |
| Order matters | Number the steps and give a completion check for each |
| Technique is hard to apply | Give one worked example and its boundary |
| Hard to discover | Tighten the trigger or add a direct reference |
| Known rule skipped under pressure | Use [pressure guidance](persuasion-principles.md) |

Keep common decisions in the main file. Link substantial branch details
directly from their decision point. Remove repetition, private context and
assumptions about the client, tools or project.

## Verify the exact version

Run [behavior scenarios](testing-skills-with-subagents.md) after every skill
change, on `--test` and whenever requested. Check selection, the target
behavior, pressure and an adjacent case. Retain regression cases for prior
failures. Rerun affected cases after each revision.

Separately check frontmatter, portability, references and the final diff.
Report the version, applied change or proposed diff, observed actions,
independent verdicts, proof paths and gaps. If a clean run or independent
grade is unavailable, state what remains unverified. Structural checks alone
cannot establish behavior.
