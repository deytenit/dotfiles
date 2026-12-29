# Trace the first incorrect transition

Start at the operation that exposed the symptom. Walk back one caller,
input source or event at a time. At each boundary compare incoming state,
outgoing state and order with a working run under the same conditions.
Use existing traces or a private reproduction. Redact sensitive values.

For example, an export targets the wrong directory. The writer received a
fallback path. The path resolver saw an empty setting. Initialization read
the setting before it was ready. Test that explanation by changing only
readiness in the isolated reproduction and observing the resolver input
and final destination without performing a real write.

If only a sequence of checks reproduces the problem, narrow the preceding
group while preserving order and resetting the fixture between runs.
Retain interacting steps when neither half fails alone.

Stop when the preceding state was valid, the identified transition introduced
the discrepancy and a targeted observation explains the downstream result.
Otherwise name the missing observation and return to diagnosis.
