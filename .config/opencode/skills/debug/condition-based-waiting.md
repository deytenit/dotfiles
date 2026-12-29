# Wait for observable readiness

For an ordering failure, name the exact condition the next operation depends
on. A job that has started can still have no usable results. Observe the
matching job's completed result and assert its contents.

Prefer the project's bounded wait or event mechanism. Subscribe before the
trigger if the event can be missed. For polling, use this contract.

1. Set a deadline and read fresh state on each attempt.
2. Return the matching observation directly. Propagate real errors.
3. At the deadline fail with the expected condition and last safe observation.
   Otherwise yield at the normal project interval before checking again.

Exercise both successful readiness and the missing-condition timeout. A
longer arbitrary delay can hide a race. When elapsed time is itself the
contract, establish the trigger first and measure the specified interval
using the project's clock conventions.
