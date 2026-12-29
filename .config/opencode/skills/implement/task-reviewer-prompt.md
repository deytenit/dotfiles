# Review the integrated change

Use the [independent review contract](../review/code-reviewer.md). Give one
fresh read-only checker the requirement version, exact scope and revision,
relevant interfaces, and current check evidence. Include only factual results
from implementation. Withhold prior verdicts, discussion and preferred fixes.

Check actual behavior against each requirement and inspect quality and test
coverage together. Identify concrete omissions, unintended extra behavior,
integration risks and missing proof. Check the combined paths even when
individual task checks passed. Return the structured assessment to the
controller. The controller handles persistence and discussion through
[review](../review/SKILL.md). No project or external writes.
