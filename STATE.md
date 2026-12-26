# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

- **task-report**: approve commit `9ebbae0`, reviewed by VonHD via claude. Reply `/relay approve task-report 9ebbae0`

## Work in progress

- **task-report**: reviewed, attempt 1 held by VonHD via chatgpt-codex-connector, merges only with the owner's approval. Asked: Add a read-only Markdown task report and usage docs under tools. Use Relay ledger history to show each task's state, wall time from open to merge/cancellation or now, chronological actors and actions across attempts, and count direct human owner actions after opening using exact policy identities. Exclude notes. Explain timing and counting limits. Provide report(events, owners, now) returning rows…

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

- 2026-12-26 00:11 UTC: VonHD via claude review **task-report**
- 2026-12-26 00:08 UTC: relay-gate checked **task-report**
- 2026-12-26 00:07 UTC: VonHD via chatgpt-codex-connector submit **task-report**
- 2026-12-26 00:06 UTC: VonHD via chatgpt-codex-connector claim **task-report**
- 2026-12-26 00:06 UTC: VonHD via chatgpt-codex-connector open **task-report**
- 2026-12-25 23:25 UTC: VonHD via claude cancel **failover-probe** (The failover test is finished. This task was never meant to be merged.)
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
