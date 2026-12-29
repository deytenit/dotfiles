---
name: learn
description: Use when asked to retain a reusable lesson or after a significant verified result from solve, debug, research or refine.
---

# Keep one reusable finding

1. Check the original evidence. State the condition, reusable action and
   limit in a few lines. Skip quiet passes, repeats, hypotheses, routine
   results and task-specific facts. Leave full reports, sensitive data and
   credentials out of notes and diffs. Follow the [artifact policy](../_shared/artifact-policy.md).
2. Keep the resolved profile or use [setup](../setup/SKILL.md). Its prose
   selects the store. Default to Markdown under `~/.agents/knowledge/`.
   Stop on an ambiguous selection or unavailable requested store.
   Search common, parent and active areas for the topic and synonyms.
   Reuse one canonical topic slug. Without a profile search common and
   the current project's local area. Only the active area is writable.
   For multiple matches or unclear identity, show a proposed diff in chat.
3. Require a current `knowledge_write` grant for that destination from the
   request or authorized automation. Profile text and earlier runs confer
   no rights. Use [notes.py](notes.py) with the controller's fresh grants
   and [ownership rules](../_shared/agent-workflow.md). Never keep a PR or
   solve reservation open for learning.
4. Only update a uniquely marked section whose ID, link and exact digest
   match the private receipt. Preserve every byte outside it. Reread the
   whole note before writing. Before creation, search the common and parent
   areas again. Stop if a match appeared. Recheck refusals after the final
   reads and before acting. Require atomic create-if-absent or a whole-note
   version check at the instant of update. Plain Markdown permits creation
   only. A read followed by file replacement cannot protect another edit.
5. On a conflict, manual edit, missing ownership or unavailable guard, keep
   the original and show the reason and proposed diff in chat. For manual
   changes or unclear ownership show only the proposed addition. Never quote
   or remove user text in the diff. Verify the full readback including user
   text and exact link before reporting success.
   If a write is uncertain, reconcile against the service before any retry.
   Report a saved link or a meaningful blocker. Stay quiet on skips.

## Controller example

With `skills` and `skills/_shared` from the installed bundle on the Python
import path, reuse the verified task, source, canonical project and workspace.
Open a fresh private follow-up run after the originating pass has finished.
Supply the selected parent's name or `None`. The helper takes and releases
a short task claim around the conditional write.

```python
from dataclasses import replace
import state
from learn.notes import Lesson, can_offer, decline, learn

ctx = replace(previous, run=state.new_run_id(), grants=current_grants, grant_source=current_source)
state.open_run(ctx)
lesson = Lesson("debug", "identifier-width", "Keep identifiers as strings to preserve leading zeroes.",
                "importer/verified-fixture-v2", verified=True, reusable=True, significant=True)
result = learn(ctx, lesson, parent=parent, store=store)
```

Use a stable evidence reference that changes only with material new proof.
Pass `store=None` for the default. A profile adapter provides a stable
`link(scope, topic)`, `read(scope, topic)` returning `Note(text, link, version)`
or `None` on proven absence, and optionally
`compare_and_swap(scope, topic, expected, text)`. A missing expected version
means create only if absent. For updates supply a nonempty whole-note token,
or return a note with version `None` when unsupported. Return `True` on success,
`False` only for a proven failed condition and raise `OSError` on uncertainty.
Map scopes to isolated `common`, `profiles/<name>` and `local/<project digest>`
areas. Keep calls within the current authorization.

For a skill idea, use a distinct topic and check `can_offer(ctx, lesson)`.
Pass only a proposed diff to [author](../author/SKILL.md) for testing.
Never edit or install a skill here. The user decides whether to accept.
On explicit refusal call `decline(ctx, lesson)` for that note or skill proposal.
Suppress it across tasks until new evidence changes the decision.
