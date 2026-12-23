---
name: hb-start
description: Start a work session on the HyperBowl editor - sync with main, see what the other person changed, and load only the guide the task needs. Use at the start of a session or before a new task in this repo.
argument-hint: "[what you want to work on]"
---

Task: $ARGUMENTS

1. Run `git status`. If there is uncommitted work, show it and ask whose it is before touching anything.
2. Run `git pull`, then `git log --format='%h %an %ar %s' -15`.
3. If no task is given above, say in a few lines what changed lately and ask what to work on. Stop there.
4. Read HANDOFF.md, pick the component(s) the task touches from its table, and read only those guides.
5. If someone else recently changed files the task needs, say so before editing.
6. Say in a few lines what you'll change, in which files, and how you'll check it. Then do it, unless something is
   genuinely unclear or risky (game files, deleting things, a file format change): ask about that first.
