# Going back when something breaks

Nothing here loses work: every step adds a new commit or restores a backup, and can itself be undone.
With Claude Code, type `/hb-rollback` and say what broke. It follows this page and asks before changing anything.

**`main` refuses force-pushes.** Don't use `git reset --hard`, `git push --force` or `git commit --amend` on pushed work.

| What broke | Go to |
|---|---|
| The editor, after the 22 December 2026 sweep | [1](#1-undo-the-22-december-2026-sweep) |
| The editor, after some other change | [2](#2-undo-any-pushed-commit) |
| You just want a version that works, right now | [3](#3-use-an-older-version-without-changing-anything) |
| Your edits that aren't committed yet | [4](#4-undo-uncommitted-edits) |
| The game itself (a lane, the ball, the camera or controller patch) | [5](#5-put-the-game-back) |
| A level project | [6](#6-get-a-level-project-back) |

Before 1 or 2, get up to date and make sure you have no unfinished work: `git status`, then `git pull`.

## 1. Undo the 22 December 2026 sweep
The last commit before it is `05fdc61`. [What it changed](progress/sweep-2026-12.md):

| Commit | What it is | Undo it if |
|---|---|---|
| `f05af26` | Bug fixes and the new interface | The editor misbehaves or you want the old interface |
| `2cf727a` | Faster tests, invisible display for screenshots | The test scripts don't work for you |

```sh
git revert --no-edit f05af26      # the old editor is back, everything else stays
```
Check it (see [After undoing](#after-undoing)), then `git push`.

- This also brings back the bugs it fixed, including ones that lose work. If only one thing is wrong, a small fix
  is better than undoing everything.
- Projects saved with the newer editor still open in the older one.
- The older editor doesn't look for the newer one's autosaves. Open them by hand: `~/.local/state/hyperbowl-editor/`.

## 2. Undo any pushed commit
```sh
git log --oneline -20             # find it
git show --stat <commit>          # check that it's the right one
git revert --no-edit <commit>     # undo it with a new commit
```
Several in a row, as one new commit (this undoes everything after `<last-good>`, **the other person's work included**,
so read the list first and ask them if any of it is theirs):
```sh
git log --format='%h %an %s' <last-good>..HEAD
git revert --no-commit <last-good>..HEAD && git commit -m "Roll back to <last-good>: <why>"
```
One file only:
```sh
git checkout <last-good> -- path/to/file && git commit -m "Restore path/to/file from <last-good>"
```
- **Conflicts?** Later work touched the same lines. `git revert --abort` takes you back to where you were; then ask the
  other person, or let Claude sort it out with you.
- **Changed your mind?** Revert the revert: `git revert --no-edit <the revert's commit>`.
- **Don't know which commit broke it?** Tell Claude how to see the problem and ask it to use `git bisect`.

### After undoing
```sh
tools/test.sh                     # or: QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
./run-editor.sh                   # opens, and you can move a piece?
git push
```

## 3. Use an older version without changing anything
Easiest: download the AppImage of a [release](https://github.com/dumbgoy88/hyperbowl-editor/releases). `v0.2.0` is the
last one before the sweep. Or put an older copy beside this one:
```sh
git worktree add ../hyperbowl-old 05fdc61 && ../hyperbowl-old/run-editor.sh   # the first start downloads Qt again
git worktree remove --force ../hyperbowl-old      # when done; deletes that folder and anything you put in it
```

## 4. Undo uncommitted edits
```sh
git diff                          # look first: this can't be fetched back from GitHub
git stash push -u -m "set aside"  # puts the edits (new files too) away; `git stash pop` brings them back
```
In Claude Code, pressing Esc twice (or `/rewind`) goes back to before an earlier message and can restore the files Claude
edited. It doesn't undo commands it ran, such as commits.

## 5. Put the game back
- **Lanes and ball skins:** in the editor, **Game → Restore Originals…**. Editors from before the sweep undo one install
  each time, so repeat it until it says there are no backups left.
- **Camera and controller patches:** untick them in the **Game** menu.
- **By hand:** backups are in `~/.local/share/HyperBowlEditor/HyperBowl Level Editor/backups/`. Each dated folder has the
  files from before that install in `originals/`; the **oldest** has the shipped ones. `Hyperbowl_unpacked.original.exe`
  is the unpatched game.
- **Last resort:** run `./install.sh` again after renaming (not deleting) the game folder.

## 6. Get a level project back
- **Edit → Undo**, or **View → Panels → Undo History**, while it's open.
- After a crash the editor offers the autosave when it starts.
- `.hbproj` files aren't in git. Use **Save Project As…** before big changes, and keep copies of ones you care about.
