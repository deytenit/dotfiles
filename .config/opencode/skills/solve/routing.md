# Choose a route from observed requirements

- `simple` means bounded behavior and known checks. Use a short ordered plan.
- `ordinary` means known outcomes across dependencies. Plan ownership,
  interfaces, dependencies, independent work and combined verification.
- `ambiguous` means at least two materially different valid outcomes. Record
  the decision as one concrete question with consequences. Technical facts
  that can be inspected are not user decisions.

A manual controller handles design dialogue and independent design review.
Delegating details does not approve the result. Present the exact numbered
document before answering the human step. A declined or changed document
cannot advance. A background run uses `--origin dispatch` and records
`clarify` for its caller. Resume with the answer in a fresh run of the same
task after rechecking current facts. No profile or origin implies a grant.

The worker fixes failed checks or confirmed findings. Limit to three attempts
then return the residual blocker. A scope, base or requirement change requires
fresh intake and affected checks. Only the exact previously recorded passing
result of the same task and copy can be proposed via `--reuse-review` with
the absolute numbered review file. Revalidate it against current evidence.
Otherwise obtain a new independent assessment before discussion.
