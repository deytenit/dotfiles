# Word a selected finding

Write in the user's chosen language and use the project's terms. Start with
the concern itself. Leave out greetings, signatures, robot prefixes and severity
labels. Avoid speaking for the user. Match the length to what the reader needs
to act.

- For an obvious correction, name the exact change and its reason. “Could we
  default only when `count` is missing? A zero limit currently returns ten.”
- For a less apparent defect, give the trigger, consequence and a way to check
  it. “If the request fails, Retry stays disabled. Can we restore it on both
  exit paths? A failed request followed by a retry should exercise this.”
- Ask a question when the answer changes the decision. Link a relevant project
  precedent only after checking it. Omit speculation, copied names and taste.

Keep one point per cause. Use blocking severity for a substantiated material
defect or requirements conflict. Use a comment for a concrete optional
improvement. Describe a missing source or test as a gap in chat.
