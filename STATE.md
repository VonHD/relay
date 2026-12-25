# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

- **loop-check**: approve commit `2260f45`, reviewed by chatgpt-codex-connector\[bot\]. Reply `/relay approve loop-check 2260f45`

## Work in progress

- **failover-probe**: working, attempt 1 held by VonHD via claude, merges only with the owner's approval. Paused: Usage limit (simulated for the failover test). Adding up works; negative values are not checked yet., until 2026-12-26T00:00:00Z. Asked: Made-up task for a failover test. Add \`demo/src/teamplan/load.py\` with one function, \`overloaded(plan, limit)\`. - \`plan\` is any iterable of \`(name, day, hours)\`. \`hours\` is a whole number, 0 or more. - Return the sorted list of names whose hours over all days add up to more than \`limit\`. Exactly \`limit\` is fine. - Negative hours or a negative limit raise \`ValueError\`. - Do not chan…
- **loop-check**: reviewed, attempt 1 held by VonHD via claude, merges only with the owner's approval, 2 of 2 corrections used. Asked: Add \`tools/spans.py\` with one function, \`minutes(start, end)\`. Both arguments are ISO 8601 texts with a UTC offset, such as \`2026-12-25T01:15:00+00:00\`. It returns the whole minutes from start to end, rounded down, as an int. - The two offsets may differ. - If end is before start, raise ValueError. - Only the standard library. Change no other file.

## Open questions

None.

## Decisions and commitments

None.

## Facts

None.

## Verified results

- **smoke-1**: merged as `6937108`, written by VonHD via claude, reviewed by VonHD via chatgpt-codex-connector, 3 tests passed
- **welcome-doc**: merged as `73a3bca`, written by VonHD via claude, reviewed by VonHD via chatgpt-codex-connector, 3 tests passed

## Last 20 events

- 2026-12-25 06:50 UTC: chatgpt-codex-connector\[bot\] review **loop-check**
- 2026-12-25 06:49 UTC: relay-gate asked **loop-check**
- 2026-12-25 06:48 UTC: relay-gate checked **loop-check**
- 2026-12-25 06:48 UTC: VonHD via claude submit **loop-check**
- 2026-12-25 06:48 UTC: VonHD via claude suspend **failover-probe** (Usage limit (simulated for the failover test). Adding up works; negative values are not checked yet.)
- 2026-12-25 06:48 UTC: VonHD via claude claim **failover-probe**
- 2026-12-25 06:47 UTC: chatgpt-codex-connector\[bot\] review **loop-check**
- 2026-12-25 06:47 UTC: VonHD via claude open **failover-probe**
- 2026-12-25 06:45 UTC: relay-gate asked **loop-check**
- 2026-12-25 06:45 UTC: relay-gate checked **loop-check**
- 2026-12-25 06:45 UTC: VonHD via claude submit **loop-check**
- 2026-12-25 06:44 UTC: chatgpt-codex-connector\[bot\] review **loop-check**
- 2026-12-25 06:42 UTC: relay-gate asked **loop-check**
- 2026-12-25 06:42 UTC: relay-gate checked **loop-check**
- 2026-12-25 06:41 UTC: VonHD via claude submit **loop-check**
- 2026-12-25 06:41 UTC: VonHD via claude claim **loop-check**
- 2026-12-25 06:40 UTC: VonHD via claude open **loop-check**
- 2026-12-25 01:15 UTC: VonHD via claude cancel **fix-check**
- 2026-12-25 01:15 UTC: VonHD via claude claim **fix-check**
- 2026-12-25 01:14 UTC: VonHD via claude open **fix-check**
