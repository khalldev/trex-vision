# trex-vision

[![test](https://github.com/khalldev/trex-vision/actions/workflows/test.yml/badge.svg)](https://github.com/khalldev/trex-vision/actions/workflows/test.yml)

Two fzf pickers for the [Rex](https://www.superlogical.com/rex/) terminal, built for working with Claude Code.

| Key | Picker | What it shows |
|---|---|---|
| `Cmd+P` | Changed Files | Files the Claude Code session in the focused pane edited, plus uncommitted files in those repositories |
| `Cmd+Shift+F` | Find in Files | Live ripgrep search in the repository the focused pane works in |

Both open in a floating pane over the current tab. `Esc` closes them.

![Changed Files, then Find in Files, each opening a file in Neovim](demo/demo.gif)

## Changed Files (`Cmd+P`)

```
▍shop-android · cart-redesign · 3 files  +78 -1
▎ ● + CartRepositoryTest.kt        +69        app/src/test/…/cart
▎ ● M CartViewModel.kt             +5    -1  app/src/main/…/cart
▎   M strings.xml                   +4        app/src/main/…/values
▍shop-ios · cart-redesign · 1 file  +12 -3
▎   M CartView.swift               +12   -3  Shop/Sources/…/Cart
```

- Files are grouped by repository. The group header names the repository, the worktree or workspace folder it sits in, and its totals. Select a header to preview `git diff --stat` for that repository.
- A folder that holds 2 to 6 repositories counts as a workspace, such as a worktree folder with one checkout per platform. Every repository in the workspace is listed, not only the ones Claude edited.

- `●` marks a file Claude edited. Claude's edits come first, newest at the top, then the other uncommitted files.
- Status: `M` modified, `+` new, `D` deleted, `✓` committed since Claude edited it.
- `+N -N` counts lines changed against `HEAD`.
- The preview shows the diff with syntax highlighting (delta), or the whole file (bat) when there is no diff. `ctrl-/` moves the preview below the list or hides it.
- `Tab` selects several files. See [Opening files](#opening-files) for `Enter` and `ctrl-o`.

How it finds the session: Rex records the Claude Code session id of each pane (for `claude --resume`). The picker reads that session's transcript in `~/.claude/projects/`, including subagents, and collects the paths of `Edit`, `Write`, `MultiEdit` and `NotebookEdit` calls. It then runs `git status` in every repository those files live in, worktrees included.

In a pane with no Claude Code session, it shows `git status` for the pane's own directory.

Files Claude changed through shell commands (`sed`, heredocs) are not in the transcript as edits. They still show up while they are uncommitted.

## Find in Files (`Cmd+Shift+F`)

```
Find > cart
▍shop-android · 1 folder · 2 names · 14 matches in 5 files
▎ cart/  app/src/main/…/shop  (folder · 6 files)
▎ CartViewModel.kt  app/src/main/…/cart  (name)
▎ CartScreen.kt  app/src/main/…/cart  (name)
▎ CartViewModel.kt:42  fun checkout(cart: Cart) {  app/src/main/…/cart
▍shop-ios · 1 name · 6 matches in 2 files
▎ CartView.swift  Shop/Sources/…/Cart  (name)
```

- Lists the project's files, grouped by repository, as soon as it opens. Typing starts a search, with ripgrep smart case and `.gitignore` respected.
- Matches folder names first, then file names `(name)`, then file content. `Enter` on a folder opens it in Finder; the preview lists its files.
- Hidden folders such as `.worktree` are searched too. `.git` and `.claude` are skipped, and `.gitignore` rules apply.
- Searches the workspace or repository of the newest file Claude edited in the pane, so a session working in a worktree searches that worktree. Otherwise it searches the pane's directory. Results are grouped by repository, so a search from a folder holding many repositories stays readable.
- The preview highlights the matching line with bat.
- See [Opening files](#opening-files) for `Enter` and `ctrl-o`.

## Opening files

| Key | Action |
|---|---|
| `Enter` | Edit in your terminal editor inside the popup, at the matching or first changed line. Quit the editor to return to the list, with your query kept. On a folder, the editor opens its file browser. |
| `ctrl-o` | Open in an IDE and close the popup: Xcode (`xed`) for `.swift`, `.m` and `.h` files, Android Studio for Gradle projects, `open` for anything else. A folder opens in Finder. |
| `Esc` | Close the popup. |

The editor is `$TREX_EDITOR`, else `$VISUAL`, else `$EDITOR`, else `nvim` when it is installed, else `vim`. Without a `~/.vimrc`, vim starts with `syntax on` and `set number`. To pick another editor:

```sh
export TREX_EDITOR=hx   # in ~/.zshrc, then restart Rex
```

For an IDE-like terminal editor, Neovim with [LazyVim](https://www.lazyvim.org) works well: syntax highlighting, LSP, file explorer and fuzzy search with no setup beyond its starter config.

`vim`, `nvim`, `nano` and `emacs` get `+LINE FILE`; `hx`, `micro`, `subl` and `zed` get `FILE:LINE`; `code` gets `-g FILE:LINE`.

## Requirements

- macOS and [Rex](https://www.superlogical.com/rex/)
- `python3` 3.9 or later (ships with the Xcode Command Line Tools), `git`, `fzf`, `ripgrep`, `bat`, `git-delta`

```sh
brew install fzf ripgrep bat git-delta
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

1. Check which of these tools are missing: rex, python3, git, fzf, rg, bat, delta.
   Check each one with `sh -c 'command -v TOOL'`, because an agent's shell can define
   `rg` as a function. Rex itself must already be installed; if `rex` is missing, stop and tell me.
2. For any missing tool other than rex, run `brew install --dry-run` for its formula first
   (fzf, ripgrep, bat, git-delta). If the dry run upgrades packages I already have,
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

## Development

The pickers are one Python file, `trex_vision.py`, with no dependencies beyond the standard library. fzf draws the UI; ripgrep, git, bat and delta do the searching and rendering.

```sh
python3 -m unittest -v                       # tests
python3 trex_vision.py changes-rows BLOCK    # rows Cmd+P would show for a Rex pane
python3 trex_vision.py search-rows DIR QUERY # rows Cmd+Shift+F would show
```

Rex pane ids come from `rex block ls`. After editing, `rex config reload` picks up changes to `init.lua`; the Python file is read on every run.

The demo GIF is recorded with [VHS](https://github.com/charmbracelet/vhs) in a fictional workspace that `demo/setup.sh` builds, so no real project shows up in it:

```sh
vhs demo/demo.tape   # writes demo/demo.gif
```

## License

MIT
