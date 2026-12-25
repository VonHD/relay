# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

- **failover-probe**: approve commit `92aefa1`, reviewed by VonHD via claude. Reply `/relay approve failover-probe 92aefa1`

## Work in progress

- **failover-probe**: reviewed, attempt 2 held by VonHD via chatgpt-codex-connector, scope revised 1 time(s), merges only with the owner's approval. Asked: Made-up task for a failover test. Add \`demo/src/teamplan/load.py\` with one function, \`overloaded(plan, limit, limits=None)\`. - \`plan\` is any iterable of \`(name, day, hours)\`. \`hours\` is a whole number, 0 or more. - Return the sorted list of names whose hours over all days add up to more than their applicable limit. Equality is fine. \`limits\` is an optional mapping from name to personal…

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

- 2026-12-25 23:20 UTC: VonHD via claude review **failover-probe**
- 2026-12-25 23:13 UTC: relay-gate checked **failover-probe**
- 2026-12-25 23:13 UTC: VonHD via chatgpt-codex-connector submit **failover-probe**
- 2026-12-25 23:12 UTC: VonHD via chatgpt-codex-connector claim **failover-probe**
- 2026-12-25 23:11 UTC: VonHD via chatgpt-codex-connector revise **failover-probe** (Support individual limits with the normal limit as fallback.)
- 2026-12-25 23:11 UTC: VonHD via chatgpt-codex-connector takeover **failover-probe** (Continue the paused failover test with a new worker at the owner's request.)
- 2026-12-25 06:51 UTC: VonHD via claude cancel **loop-check**
- 2026-12-25 06:51 UTC: relay-gate asked **loop-check**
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
