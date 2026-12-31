# Switching the gate on

For a new repository. It is already done for this one. It takes about ten minutes, in this order, and the gate enforces nothing until all three steps are done.

## 1. Make a key that only the gate will use

In a terminal on your computer (PowerShell works), run this and press Enter at each question. Leave the passphrase empty, because the gate has nobody to type it:

    ssh-keygen -t ed25519 -f relay_key

Then check it. This must print one line starting `ssh-ed25519` without asking for a passphrase:

    ssh-keygen -y -f relay_key

It makes two files: `relay_key` (secret) and `relay_key.pub` (public).

In the repository, open **Settings > Deploy keys > Add deploy key**. Paste the contents of `relay_key.pub`, name it `relay-gate`, tick **Allow write access** and save.

## 2. Give the key to the gate, and to nothing else

1. Open **Settings > Environments > New environment** and name it `relay-gate`.
2. Under **Deployment branches and tags**, choose **Selected branches and tags** and add only `main`. Do this before the next step. Without it, a workflow on any branch could use the key.
3. Under **Environment secrets**, add `RELAY_DEPLOY_KEY` and paste the whole contents of `relay_key`, including the first and last lines. Both halves must come from the same run of the command.
4. Delete both files from your computer. Never paste the secret one into a chat.

## 3. Lock the branches

1. Download [`ruleset.json`](ruleset.json).
2. Open **Settings > Rules > Rulesets > New ruleset > Import a ruleset** and choose the file.
3. Check that it is active, covers `main` and `relay-ledger`, and lists only **Deploy keys** as able to bypass it. Then create it. If GitHub refuses the file or drops **Deploy keys** from the bypass list, stop there and say so; without that bypass the gate itself would be locked out.

From then on, only the gate can change `main`. To change the gate itself, the owner comments `/relay adopt NUMBER COMMIT` on the control issue, with the pull request's number and its full commit id. If the gate is broken and can't do that, the owner sets the ruleset to **Disabled**, merges the pull request, and sets it back to **Active**.

## Approving from a phone

Copy the line from `STATE.md` into a comment on the control issue. It names the whole commit, because two commits that begin alike are quickly made:

    /relay approve TASK 1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d

GitHub marks comments that an app writes for you, so a Claude cloud thread cannot approve as you. A program on your own computer that uses your GitHub login directly is not marked. Do not give one to an agent.
