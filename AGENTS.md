# Rules for AI agents (read before touching git)

Two people work on this repo: **dumbgoy88** and **OhioTapwater**. Each of them uses AI coding agents.
Everyone commits straight to `main`. There are no feature branches or forks. So whenever you work here,
someone else may be pushing to the same branch. Follow these rules exactly.

Project context lives in [HANDOFF.md](HANDOFF.md). Read it after this file. It is one page and lists a short guide per
component. Read the guide for the part you're changing, and leave the rest of `docs/` until you need it.

Claude Code users: `/hb-start`, `/hb-ship` and `/hb-rollback` (in `.claude/skills/`) run these rules for you.
[docs/WORKING-WITH-CLAUDE.md](docs/WORKING-WITH-CLAUDE.md) is the short guide for the humans.

## Branch protection already on `main` (GitHub ruleset "Protect main")
- Force-pushes are rejected. History cannot be rewritten.
- `main` cannot be deleted.
- History must be linear. A push that contains a merge commit is rejected. Always rebase; never merge.

Never try to get around these. Do not disable or edit the ruleset, and do not change repo settings,
collaborators or rulesets through `gh api` or the web UI. Only a human makes those changes, by hand.

## Start of every session
```sh
git config pull.rebase true && git config rebase.autoStash true   # harmless if already set
git status                       # uncommitted work here belongs to a human: ask before touching it
git pull                         # rebases onto the latest main
git log --oneline -15            # see what the other person changed recently
```
If the recent log shows the other person working in the files you're about to change, tell your human
before you start.

## While working
- **Commit small and often.** Make one logical change per commit and write a message that says what
  changed and why. Push soon after you commit. Unpushed work that sits around turns into large conflicts.
- **Test before every push.** Run the tests that cover what you changed (see Tests in HANDOFF.md).
  Never push code that breaks `pytest` or keeps the editor from starting.
- **Stage files by name.** Do not run `git add -A` or `git add .`: they pick up test projects,
  scratch files, `.venv` and other junk. Never commit game data, `research/`, `*.hbproj` test files,
  secrets or large binaries.
- **Leave git identity alone.** Don't change `user.name` or `user.email`. Commits should show which
  human they came from.
- **Paths in HANDOFF.md and the guides** (`~/Games/Hyperbowl/...`) are dumbgoy88's machine. Ask your human where the
  game is installed on theirs. Ask before writing to an installed game's `Data/` folder, and back it up first.

## Pushing
```sh
git pull          # rebase onto anything pushed while you worked
# re-run the relevant tests if the pull brought in changes
git push
```
If the push is rejected (`fetch first` / `non-fast-forward`), run `git pull` and resolve any conflicts,
re-test, then push again. **Never** use `--force`, `--force-with-lease`, or `git push origin +main`.

## Resolving conflicts
- Keep the intent of both sides. The other side's code was written on purpose by a collaborator.
  Do not simply take "ours" or "theirs" for a whole file.
- The README "Latest updates" list and `docs/progress/*.md` are logs that people add to.
  On a conflict, keep **both** entries and order them by date/time (newest first in the README).
- `HANDOFF.md` and the component guides describe the current state. Combine both sides' facts and drop stale lines.
- If you can't tell how two changes should combine, stop and ask your human instead of guessing.
  To back out of a rebase, run `git rebase --abort`.
- After resolving: `git add <files>` → `git rebase --continue` → run the tests → push.

## Undoing mistakes (revert, never rewrite)
Step-by-step instructions for every case, including the game's files: [docs/ROLLBACK.md](docs/ROLLBACK.md).
Commits on `main` are shared. Undo them by adding new commits:
```sh
git revert <sha>                                   # undo one commit
git revert --no-commit <good-sha>..HEAD && git commit -m "Roll back to <good-sha>"   # undo a range
git checkout <good-sha> -- path/to/file && git commit -m "Restore file from <good-sha>"  # one file
```
Never run `git reset --hard`, `git rebase -i`, `git commit --amend` or `git push --force` on commits
that are already pushed. Run `git reset --hard origin/main` only when your human explicitly asks, and
only after checking `git status`, because it destroys uncommitted work. `git reflog` can recover
local commits that seem to be lost.

## Never, without explicit permission from your human in this session
- Delete branches or tags, or push tags. A `v*` tag publishes a GitHub Release.
- Run destructive commands such as `git clean -fdx`, `git reset --hard` or `git checkout -- .`
  on a working tree that has uncommitted changes.
- Rewrite, squash or reorder any commit that has already been pushed.
