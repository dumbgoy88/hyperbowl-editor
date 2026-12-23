---
name: hb-rollback
description: Undo changes in the HyperBowl editor repo, or put back the game's files, without losing work or rewriting history. Use when something broke and the user wants to go back, revert or undo.
argument-hint: "[what broke, or a commit id]"
---

What to undo: $ARGUMENTS

Read docs/ROLLBACK.md and follow the matching section.

1. Work out which it is: uncommitted edits, a pushed commit or range, one file, a level project, or the game's files.
2. Before changing anything, list exactly what will be undone (`git log --oneline <range>`, `git diff --stat`), and
   whether it includes the other person's commits. Wait for a clear yes.
3. Undo with new commits (`git revert`), never `reset --hard`, `clean`, amend or a force push on shared work.
4. Run `tools/test.sh` (or plain pytest if that script was rolled back), start the editor, and only then push.
5. Report what was undone, what was kept, and the command that brings it back.
