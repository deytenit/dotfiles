---
name: review-changes
description: Use when the user asks to review an existing PR, MR, patch, revision, branch, local changes, code, document, design, or other specified work, assess its readiness, draft review comments, or re-review an update.
---

# Review changes

Give an independent judgment on the exact subject the user names. A standalone artifact is enough. Receiving feedback on your own work and asking for a second reviewer during implementation are separate tasks.

Keep the subject unchanged. The only permitted external writes in this workflow are **private review drafts for the user to check**. Never publish, approve, merge, open external tickets or change review status. “Would you approve?” asks for an opinion. Chat-only or read-only requests disable all writes.

1. Read [environment.md](environment.md). Identify the subject, scope, version and available evidence. Resolve ambiguity before choosing a target.
2. Read [review.md](review.md). Assess the task and the solution. Form a preliminary judgment before consulting other reviews. Reconcile any new evidence and decide what would actually prevent acceptance.
3. For actionable findings, read [comments.md](comments.md). Select the type and location of each comment. Check for duplicates. Zero comments is a valid outcome.
4. Only after selection, read [voice.md](voice.md) to phrase the comments. Follow the draft checks in [comments.md](comments.md). Save eligible drafts automatically where supported unless the user restricted delivery. Private drafts start directly with the feedback, without a robot prefix or signature. Keep undeliverable text in chat.
5. Give the user a short verdict in their language. Would you accept this as it stands? What, specifically, blocks it? Cite relevant lines, sections or evidence, distinguish optional improvements, and state what you checked and what remains uncertain. Report saved drafts separately from text prepared only in chat. If there are no findings, say so plainly.
