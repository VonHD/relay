# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

- **task-waits**: approve commit `f2da953`, reviewed by chatgpt-codex-connector\[bot\]. Reply `/relay approve task-waits f2da953`

## Work in progress

- **task-waits**: reviewed, attempt 1 held by VonHD via claude, merges only with the owner's approval. Asked: Show who each task was waiting for, so that we can see whether the owner, a reviewer or a worker costs the most time. Add \`tools/waits.py\` with a pure function \`waits(events, now)\`. \`events\` is what \`Gate.history()\` returns: a list of dictionaries in ledger order with at least \`at\` (ISO 8601 with an offset), \`folder\`, \`name\`, \`actor\`, \`op\` and \`state\`. \`now\` is an aware datet…

## Delegated by the owner

Nothing. Every merge that needs the owner waits for the owner.

## Merged under a delegation

None.

## Open questions

None.

## Decisions and commitments

None.

## Facts

None.

## Verified results

- **next-step**: merged as `f7eaa08`, written by VonHD via claude, reviewed by chatgpt-codex-connector\[bot\], 28 tests passed
- **smoke-1**: merged as `6937108`, written by VonHD via claude, reviewed by VonHD via chatgpt-codex-connector, 3 tests passed
- **task-report**: merged as `9ebbae0`, written by VonHD via chatgpt-codex-connector, reviewed by VonHD via claude, 4 tests passed
- **unfinished**: merged as `019dc11`, written by VonHD via chatgpt-codex-connector, reviewed by VonHD via claude, 4 tests passed
- **welcome-doc**: merged as `73a3bca`, written by VonHD via claude, reviewed by VonHD via chatgpt-codex-connector, 3 tests passed

## Last 20 events

- 2026-12-30 23:40 UTC: chatgpt-codex-connector\[bot\] review **task-waits**
- 2026-12-30 23:38 UTC: relay-gate asked **task-waits**
- 2026-12-30 23:37 UTC: relay-gate checked **task-waits**
- 2026-12-30 23:37 UTC: VonHD via claude submit **task-waits**
- 2026-12-29 17:10 UTC: VonHD via claude cancel **pilot-stock**
- 2026-12-29 17:09 UTC: chatgpt-codex-connector\[bot\] review **pilot-stock**
- 2026-12-29 17:09 UTC: VonHD via claude cancel **pilot-renewals**
- 2026-12-29 17:08 UTC: chatgpt-codex-connector\[bot\] review **pilot-renewals**
- 2026-12-29 17:06 UTC: relay-gate asked **pilot-stock**
- 2026-12-29 17:06 UTC: relay-gate asked **pilot-renewals**
- 2026-12-29 17:06 UTC: relay-gate checked **pilot-stock**
- 2026-12-29 17:06 UTC: VonHD via claude submit **pilot-stock**
- 2026-12-29 17:06 UTC: relay-gate checked **pilot-renewals**
- 2026-12-29 17:06 UTC: VonHD via claude submit **pilot-renewals**
- 2026-12-29 17:05 UTC: VonHD via claude cancel **ticket-summary** (The exercise is finished. It was never meant to be merged.)
- 2026-12-29 17:05 UTC: VonHD via claude claim **pilot-stock**
- 2026-12-29 17:05 UTC: VonHD via claude claim **pilot-renewals**
- 2026-12-29 17:05 UTC: chatgpt-codex-connector\[bot\] review **ticket-summary**
- 2026-12-29 17:04 UTC: VonHD via claude open **pilot-stock**
- 2026-12-29 17:03 UTC: VonHD via claude open **pilot-renewals**
