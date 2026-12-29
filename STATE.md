# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

- **task-waits**: approve commit `ece827a`, reviewed by chatgpt-codex-connector\[bot\]. Reply `/relay approve task-waits ece827a`

## Work in progress

- **pilot-renewals**: failed, attempt 1 held by VonHD via claude, merges only with the owner's approval, 1 of 2 corrections used. Asked: Made-up exercise, never to be merged. Add \`demo/src/teamplan/renewals.py\`, using only the Python standard library, with three functions about subscriptions. A subscription is a dict: \`id\`, \`start\` (a \`date\`), \`every\` (a whole number, 1 or more), \`unit\` (\`day\`, \`week\`, \`month\` or \`year\`), and optionally \`ends\` (a \`date\` or None), \`paused\` (a list of \`\[first, last\]\` pai…
- **pilot-stock**: checked, attempt 1 held by VonHD via claude, merges only with the owner's approval. Asked: Made-up exercise, never to be merged. Add \`demo/src/teamplan/stock.py\`, using only the Python standard library, with three functions about stock counts that several devices change while offline. A state is a dict from item name to count. An item that is missing has count 0. \*\*replay(state, events)\*\* applies events and returns \`(new\_state, shortages)\`. - An event is a dict: \`id\`, \`at\` …
- **task-waits**: reviewed, attempt 1 held by VonHD via claude, merges only with the owner's approval. Asked: Show who each task was waiting for, so that we can see whether the owner, a reviewer or a worker costs the most time. Add \`tools/waits.py\` with a pure function \`waits(events, now)\`. \`events\` is what \`Gate.history()\` returns: a list of dictionaries in ledger order with at least \`at\` (ISO 8601 with an offset), \`folder\`, \`name\`, \`actor\`, \`op\` and \`state\`. \`now\` is an aware datet…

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
- 2026-12-29 17:03 UTC: relay-gate asked **ticket-summary**
- 2026-12-29 17:02 UTC: relay-gate checked **ticket-summary**
- 2026-12-29 17:02 UTC: VonHD via claude submit **ticket-summary**
- 2026-12-29 17:01 UTC: VonHD via claude claim **ticket-summary**
- 2026-12-29 17:01 UTC: chatgpt-codex-connector\[bot\] review **task-waits**
- 2026-12-29 17:01 UTC: VonHD via claude takeover **ticket-summary** (Astra stopped after part 1 and handed this over on the inbox. The owner allowed this one takeover for the exercise.)
- 2026-12-29 16:59 UTC: VonHD via chatgpt-codex-connector revise **ticket-summary** (Keep phone output compact while preserving the complete overdue list.)
