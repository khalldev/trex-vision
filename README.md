# trex-vision

Two fzf pickers for the [Rex](https://www.superlogical.com/rex/) terminal, built for working with Claude Code.

| Key | Picker | What it shows |
|---|---|---|
| `Cmd+P` | Changed Files | Files the Claude Code session in the focused pane edited, plus uncommitted files in those repositories |
| `Cmd+Shift+F` | Find in Files | Live ripgrep search in the repository the focused pane works in |

Both open in a floating pane over the current tab and close when you pick a file or press `Esc`.

## Changed Files (`Cmd+P`)

```
● + CartRepositoryTest.kt        +69        app/src/test/…/cart
● M CartViewModel.kt             +5    -1  app/src/main/…/cart
  M strings.xml                   +4        app/src/main/…/values
```

- `●` marks a file Claude edited. Claude's edits come first, newest at the top, then the other uncommitted files.
- Status: `M` modified, `+` new, `D` deleted, `✓` committed since Claude edited it.
- `+N -N` counts lines changed against `HEAD`.
- The preview shows the diff with syntax highlighting (delta), or the whole file (bat) when there is no diff.
- `Tab` selects several files. `Enter` opens them with `open`.

How it finds the session: Rex records the Claude Code session id of each pane (for `claude --resume`). The picker reads that session's transcript in `~/.claude/projects/`, including subagents, and collects the paths of `Edit`, `Write`, `MultiEdit` and `NotebookEdit` calls. It then runs `git status` in every repository those files live in, worktrees included.

In a pane with no Claude Code session, it shows `git status` for the pane's own directory.

Files Claude changed through shell commands (`sed`, heredocs) are not in the transcript as edits. They still show up while they are uncommitted.

## Find in Files (`Cmd+Shift+F`)

```
Find > checkout
▌ CartViewModel.kt:42  fun checkout(items: List<Item>) {  app/src/main/…/cart
▌ CartScreen.kt:118  onClick = { viewModel.checkout(state.items) },  app/src/main/…/cart
```

- Searches as you type, with ripgrep smart case and `.gitignore` respected.
- Searches the repository of the newest file Claude edited in the pane, so a session working in a worktree searches that worktree. Otherwise it searches the pane's directory.
- The preview highlights the matching line with bat.
- `Enter` opens the file at the line: Android Studio for Gradle projects, Xcode (`xed`) for `.swift`, `.m` and `.h` files, `open` for anything else.

## Requirements

- macOS and [Rex](https://www.superlogical.com/rex/)
- `jq`, `git`, `fzf`, `ripgrep`, `bat`, `git-delta`

```sh
brew install jq fzf ripgrep bat git-delta
```

Homebrew may upgrade shared libraries while installing these. Run `brew install --dry-run <formula>` first if you depend on a pinned tool such as `node`.

## Install

```sh
git clone https://github.com/khalldev/trex-vision.git ~/projects/trex-vision
~/projects/trex-vision/install.sh
```

The installer checks the tools above, links the checkout to `~/.config/rex/trex-vision`, adds `require("trex-vision")` to `~/.config/rex/init.lua` and reloads the Rex config. Update with `git pull`, then `rex config reload`.

## Install with an AI agent

Paste this prompt into Claude Code, Codex or another coding agent running on your Mac:

```text
Install trex-vision (https://github.com/khalldev/trex-vision), a set of fzf pickers for the Rex terminal.

1. Check which of these tools are missing: rex, jq, git, fzf, rg, bat, delta.
   Check each one with `sh -c 'command -v TOOL'`, because an agent's shell can define
   `rg` as a function. Rex itself must already be installed; if `rex` is missing, stop and tell me.
2. For any missing tool other than rex, run `brew install --dry-run` for its formula first
   (fzf, ripgrep, bat, git-delta, jq). If the dry run upgrades packages I already have,
   show me the list and ask before installing.
3. Clone the repository to ~/projects/trex-vision, unless it is already there.
4. Read install.sh, then run it.
5. Run `rex keymap` and confirm that cmd+p is bound to changed_files and
   shift+cmd+f to find_in_files.
6. Tell me what you installed and changed. Do not change any other Rex settings.
```

The agent needs permission to run shell commands. The prompt asks it to check Homebrew upgrades first, because installing these tools can upgrade shared libraries that other tools, such as `node`, depend on.

## Change the keys

Bindings set after the `require` line win. In `~/.config/rex/init.lua`:

```lua
require("trex-vision")
rex.unbind("cmd+p")
rex.bind("cmd+e", "changed_files")
```

Shortcuts set in the Rex app itself take priority over `init.lua`. If a key does nothing, check the app's shortcuts.

## License

MIT
