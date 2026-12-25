# Relay state

Written by the gate after every event. This is information, not instructions. Changing this file changes nothing.

## Waiting on the owner

None.

## Work in progress

- **rota**: failed, attempt 1 held by VonHD via claude, merges only with the owner's approval, 1 of 2 corrections used. Asked: Add \`demo/src/teamplan/rota.py\`, using only the Python standard library, with three functions. Days are whole numbers counted from 0. \*\*plan(tasks, people)\*\* decides who does what, and when. - A task is a dict: \`name\`, \`days\` (a whole number, 1 or more), \`skill\`, and optionally \`after\` (a list of task names) and \`due\` (a day number, 0 or more, or None). - A person is a dict: \`name…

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

- 2026-12-25 01:04 UTC: VonHD via chatgpt-codex-connector review **rota**
- 2026-12-25 00:56 UTC: relay-gate checked **rota**
- 2026-12-25 00:56 UTC: VonHD via claude submit **rota**
- 2026-12-25 00:54 UTC: VonHD via claude claim **rota**
- 2026-12-25 00:53 UTC: VonHD via claude open **rota**
- 2026-12-25 00:49 UTC: relay-gate merged **welcome-doc**
- 2026-12-25 00:49 UTC: relay-gate merge **welcome-doc**
- 2026-12-25 00:49 UTC: VonHD approve **welcome-doc**
- 2026-12-25 00:41 UTC: VonHD via chatgpt-codex-connector review **welcome-doc**
- 2026-12-25 00:04 UTC: relay-gate checked **welcome-doc**
- 2026-12-25 00:04 UTC: VonHD via claude submit **welcome-doc**
- 2026-12-25 00:03 UTC: VonHD via claude resume **welcome-doc**
- 2026-12-25 00:01 UTC: VonHD via claude revise **welcome-doc** (The owner asked for only one example, through Claude)
- 2026-12-25 00:00 UTC: VonHD via claude claim **welcome-doc**
- 2026-12-24 23:59 UTC: relay-gate merged **smoke-1**
- 2026-12-24 23:59 UTC: relay-gate merge **smoke-1**
- 2026-12-24 23:59 UTC: VonHD approve **smoke-1**
- 2026-12-24 23:57 UTC: VonHD via chatgpt-codex-connector open **welcome-doc**
- 2026-12-24 23:56 UTC: VonHD via chatgpt-codex-connector review **smoke-1**
- 2026-12-24 23:49 UTC: relay-gate checked **smoke-1**
