# Multi-task planning contract

Read the exact approved input or clear assignment, relevant project instructions,
source paths, constraints and caller's manifest if supplied. Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md). A worker writes only the
assigned fresh plan, preserves concurrent work and never delegates or executes.

## Coordination index

Start with the input and version, delivery goal and scope. List task IDs with
links to their sections, predecessors, owner, writable files and observable
result. Sequence producers before consumers and writers of a shared file
one after another. Only independent inputs and disjoint writes allow parallel
work. Give integration and the combined check a clear owner.

## Task details

- Name the exact files to create, change or remove, the relevant symbols and
  the responsibility of each. Include tests and supporting data. Identify
  read-only dependencies separately.
- Describe the contract a consumer relies on. Include relevant names, types,
  inputs, outputs, errors and compatibility requirements. Label new contracts
  as proposals within the approved design. Specify behavior in enough detail
  to implement without prescribing every line.
- Order the smallest useful steps. Give each check's working directory,
  project-declared command or manual procedure, and observable expectation.
  For a reproducible defect, identify the initial failing assertion and the
  expected passing behavior after correction. For a visual change name the
  states to compare and evidence to capture.

For example, if an importer now returns a rejected row count, specify its
type and zero case before the summary view consumes it. Verify the count
for a mixed import and check that a clean import shows no warning.

Check coverage, ordering, ownership and consistent contracts across tasks.
Flag missing facts or material decisions to the controller. Return the plan's
absolute path, index location, verification sources and gaps in compact form.
