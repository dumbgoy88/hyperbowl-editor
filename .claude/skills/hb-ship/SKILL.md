---
name: hb-ship
description: Test, commit and push finished work on the HyperBowl editor safely to the shared main branch. Use when the user asks to commit, push or ship.
---

1. `git status` and `git diff`. Leave out anything unrelated to this work. Never add game files, `*.hbproj` or secrets.
2. Run `tools/test.sh`. If it fails, fix it or stop and report; don't push a failure.
3. If the interface changed, look at a screenshot (`tools/offscreen.sh` with `tools/editor_shot.py`; on a computer
   without KDE, ask before opening a window).
4. Update the component's guide if a lasting fact changed. For something players will notice, add a dated entry at the
   top of "Latest updates" in README.md.
5. `git add` the files by name. One logical change per commit, saying what changed and why.
6. `git pull`. If it brought in changes, run `tools/test.sh` again. Resolve conflicts as AGENTS.md says.
7. `git push`. If rejected, repeat step 6. Never force.
8. Report the commit IDs, what was tested, and what wasn't (for example, not tried in the real game).

Don't push tags: a `v*` tag publishes a release.
