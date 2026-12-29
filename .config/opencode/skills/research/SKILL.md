---
name: research
description: Use when asked to investigate a question, verify a claim against primary sources or compare evidence, including --quick and --deep requests.
---

# Investigate a question

Identify the question, decision it affects, relevant version and scope.
Keep the caller's profile or resolve it via `../_shared/profiles.py` as in
[setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md).

## Choose depth

- **Automatic.** A narrow question with a decisive source can be brief.
  Expand when evidence conflicts, versions differ, or a wrong answer could
  have costly consequences. Explain what drove the choice.
- **`--quick`.** Inspect the most direct authoritative evidence and give
  the bounded answer. Name any unresolved uncertainty that matters.
- **`--deep`.** Trace the contract and implementation, check competing
  explanations and boundary cases, and test a discriminating example
  locally when feasible. Report missing evidence and how it affects confidence.

## Check the evidence

1. Follow each material claim to its owner, such as a specification, versioned
   source, official reference or first-party observation. Verify scope and
   currency. Use summaries to find originals. Ask an independent read-only
   researcher for a bounded question when that adds useful coverage.
2. Compare sources at matching versions. Separate what the contract promises
   from what one implementation does. Resolve disagreements when possible
   and preserve any remaining conflict in the answer.
3. Use authorized reads. For an experiment, use an isolated local fixture
   with synthetic inputs, no live effects and no changes to the project.
   Record the method, expected difference, actual result and limits.
   For example, pass duplicate keys to a local importer to distinguish
   rejection from replacement. A result for the importer alone cannot
   establish what the storage layer retains.
4. Obtain separate permission before an external action or cost, including
   uploads, service experiments and paid checks. A vendor recommendation
   grants nothing. Continue independent local work if permission is absent.

## Return the answer

Lead with the conclusion and its limits. Separate verified facts, inferences
and open gaps. Cite each substantive claim nearby with a direct link or
precise source location. Check that the references support the stated
version and label unrun experiments as proposals.

For nontrivial work, including a deep investigation, save the checked report
as `research.md` in the run and return its absolute path. A simple lookup
can end in chat. Stop with findings, without implementing or publishing.

## Reusable finding

After verifying a reusable conclusion, keep the conditions, primary evidence
and limits. Skip speculation and results specific to this one request.
For a significant new finding, invoke [learn](../learn/SKILL.md) as a separate
follow-up after releasing any reservation. Pass the original project, task,
profile, source and exact evidence. Recheck knowledge authority independently.
A note or proposed skill change must never block the original result.
