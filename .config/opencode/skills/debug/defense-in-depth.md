# Protect distinct boundaries

Use this after confirming a cause when another entry path could reproduce
a harmful effect. Trace the invariant to each boundary with enough context
to enforce it. Add only protections inside the authorized scope.

For an export sent to the wrong destination, distinguish three failure modes.

| Boundary | Invariant | Check |
| --- | --- | --- |
| Input | A target is present and well formed | Reject an empty target |
| Domain | The resolved target belongs to the request | Exercise an internal caller with a mismatched target |
| Effect | The current context still permits this destination | Simulate changed permissions before the write |

Verify each guard independently with an isolated substitute for the effect.
Check that valid input still succeeds and rejected cases cause no write.
Keep diagnostics limited to safe context. Repeated checks of the same
assumption add little protection. Report broader follow-up separately.
