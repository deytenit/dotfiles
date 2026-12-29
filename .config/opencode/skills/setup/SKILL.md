---
name: setup
description: Use when a user wants to create, inspect or update a local project profile, or profile selection is missing or ambiguous.
---

# Set up a local profile

1. Read the applicable instructions and project documentation in the actual
   workspace. Inspect the available tools and specialists using read-only
   checks. Ask only for information you still need.
2. Run the sibling helper from the project directory. Locate it relative to
   this skill even when the skill is linked. With the installed bundle,
   this command resolves inline dependencies and inspects the active profile

   ```sh
   uv run --no-project "$HOME/.agents/skills/_shared/profiles.py"
   ```

   An explicit `--profile NAME` applies to this run. Otherwise pass the saved
   `--inherited NAME` across calls, chats and working copies. Fresh runs use
   the deepest matching root. Keep the chosen name throughout the run.
   With no match, offer setup and keep universal commands available. If the
   selection is invalid or tied, ask which profile or setting to use. In the
   background report the conflict and continue only independent actions.
3. Read the selected file and any parent. Keep integration guidance in the
   local prompt. Keep credentials in the host's authentication store. A
   profile, its prompt and its specialists grant no authority. Apply the
   current project rules and verify permission separately for each action.
4. Propose a new file or a focused edit to the current bytes. Preserve manual
   text, comments and line endings. Show the full new file or only the diff.
   If a specialist is missing, offer to connect an existing one or create one
   through `author`. Wait for that separate choice before either action.
5. After explicit approval, check the exact proposal again as described below.
   Apply only the approved edit against the same original, or exclusively
   create a new file. If the file changed, rebuild from the latest bytes,
   show a fresh diff and ask again. Read back the saved bytes and verify
   selection with `--profile NAME`.

## Example

A new `~/.agents/profiles/shop/PROFILE.md` can contain

```markdown
---
name: shop
roots:
  - ~/projects/shop
dispatch:
  concurrency: 2
refine:
  interval: 1h
  attempts: 3
---

Consult the project backlog. Check keyboard navigation for interface changes.
```

Use a directory name starting with a letter or digit and containing only
ASCII letters, digits, dots, underscores or hyphens. Reserve `local` and
`dispatch`. Roots are absolute or home-relative. An optional `extends: base`
adds one parent. The child keeps its own name and roots, overrides individual
settings and appends its prompt after the parent's. The example uses the
defaults. Concurrency is a positive integer and the interval accepts positive
whole minutes or hours, such as `45m` or `1h`. `refine.attempts` is the maximum
failed attempts per stable issue across passes, from one to three. Respect
a stricter request. These are limits, never permission to start an action.

Look for specialists in the returned `skill_dirs`, child first. Before
reading one, verify its resolved path stays inside the chosen directory.

## Preview and check

Feed the complete proposed UTF-8 bytes to the helper's standard input with
`--preview shop`. Keep the returned `fingerprint` with that proposal. For
example, this command reads the proposed bytes from a private working file

```sh
uv run --no-project "$HOME/.agents/skills/_shared/profiles.py" --preview shop < "$proposal"
```

After approval, repeat with the same input and append `--check "$fingerprint"`.
Only `unchanged` confirms the target, original and proposal still match.
On `conflict`, inspect the returned diff for intervening edits and rebuild the
proposal. Both commands are read-only. A fingerprint records content and
does not establish user approval.
