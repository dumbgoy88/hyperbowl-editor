# Working on this project with Claude Code

For the two people on this project. Claude reads the project's rules by itself (`CLAUDE.md` → `AGENTS.md` → `HANDOFF.md`),
so you don't need to explain the repo, the file formats or the git rules.

## Once
1. Get the project and the game: `git clone https://github.com/dumbgoy88/hyperbowl-editor.git`, then `./install.sh` in it.
   It puts the game in `~/Games/Hyperbowl`.
2. Add the test tools: `.venv/bin/pip install pytest-xdist capstone pefile unicorn`
3. Install [Claude Code](https://claude.com/claude-code), open a terminal **in the project folder**, and run `claude`.
4. If your game is somewhere else, tell Claude once: *"My game is in /path/to/game. Remember that."* Paths in the guides are
   dumbgoy88's computer.

## Each time
| Type | What happens |
|---|---|
| `/hb-start make ramps snap to the lane edge` | Gets the latest work, checks what the other person changed, reads only the guide it needs, says its plan |
| *(work with it, try the result)* | |
| `/hb-ship` | Tests, commits, gets the latest again, pushes |
| `/hb-rollback the outliner is empty` | Finds the cause, shows what would be undone, asks, then undoes it safely |
| `/clear` | Forgets the conversation. **Do this between tasks** |

Tell the other person what you're about to work on. You both push to `main`, so two people in the same file means conflicts.

## Getting more for less
Claude re-reads the whole conversation with every message, so long chats cost more and get less accurate.

- **One task per conversation**, then `/hb-ship` and `/clear`. Anything worth keeping belongs in the guides, not the chat.
- **Point at things.** Name the menu, panel or file, or paste a screenshot. "The Grid box in the toolbar" beats "the UI".
- **Say what done looks like.** "Pressing G switches the grid on and off, it's in Help, and there's a test."
- **For anything big, plan first.** Shift+Tab switches to plan mode: Claude looks around and proposes, and changes nothing
  until you agree. Correcting a plan is much cheaper than correcting code.
- **Stop it early.** Esc interrupts. If it's going the wrong way, say so then; don't wait for it to finish.
- **After two failed fixes, start over.** `/clear`, then describe the problem and what didn't work.
- **Use a smaller model for small jobs** (`/model`): wording, colours, one button. Use the strongest for file formats, collision
  and exports.
- **Skip "read everything" or "check the whole project".** The guides exist so it doesn't have to.
- **Ask for tests, not promises.** `tools/test.sh` takes about 20 seconds.

### Prompts that work here
- *"/hb-start Bug: I select two boxes, press Ctrl+D, and only one is copied. Write a test that shows it, then fix it."*
- *"/hb-start Add a wedge shape next to Ramp in the Add menu, with its size in Properties. Keep it to that."*
- *"/hb-start Pick the smallest useful idea from docs/PLAN-editor-qol.md and plan it. Don't write code yet."*
- *"What did the other person change this week, in plain words? Don't change anything."*

## Keep an eye on
- **"Tests pass" isn't "works in the game".** For anything that changes a lane's shape, collision or textures, use
  **Install & Play** and bowl on it.
- **Close the game before letting Claude test in it**, and say whether your own lane is installed.
- **Say no** to force-pushes, `git reset --hard`, deleting backups, pushing a `v*` tag (that publishes a release), or adding game
  files to git. This repo is public.
- Broke something? [ROLLBACK.md](ROLLBACK.md). Nearly everything can be undone.
