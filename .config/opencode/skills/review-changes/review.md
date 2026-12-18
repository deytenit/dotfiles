# Independent assessment

## Establish intent

Read the request, linked task, acceptance criteria, relevant decisions and project guidance. Separate requirements from the author's proposed solution. Identify the problem being solved, who relies on the result, and which existing guarantees must survive. Check whether the task itself conflicts with those guarantees.

## Check the work

- Trace the affected path through real callers, contracts and dependencies. For a document or design, follow what a reader would decide or do. Compare with nearby solutions and the previous behavior when available.
- Examine correctness, usability, architectural boundaries, cost, compatibility and coverage where relevant. Identify what the change introduces, what it leaves unchanged and what it explicitly promises to fix.
- Inspect applicable tests, examples and check results. When a focused reproduction would settle a material question, use safe, isolated verification. Match the input to a supported contract or real producer. A mock proves what happened with that input. Establish separately whether it matters here.
- For each potential finding, locate the evidence, triggering condition and consequence. Look for an existing safeguard or a legitimate reason for the design. Compare proposed fixes against the same constraints, including guarantees they might lose.

## Decide independently

When available and permitted, use a fresh read-only reviewer for an independent pass. Supply neutral scope, source materials, requirements and verification evidence. Withhold preferred conclusions, previous discussion and your own verdict. Validate its findings yourself. If working inline, keep the same order and be honest about any prior exposure.

Decide provisionally before reading review threads. Then check discussion for decisions, counterexamples and already addressed findings. Separate defects, credible risks, open questions and preferences. A concrete architectural or requirements conflict can matter even without a runtime failure.

Apply the same standard whether the user likes or dislikes the work. On challenge, test the specific claim. If the verdict changes, name the new fact or mistake that changed it. If evidence is insufficient, say which decision remains open and why.
