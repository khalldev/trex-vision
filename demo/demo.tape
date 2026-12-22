# Records demo/demo.gif. Run from the repo root: vhs demo/demo.tape
# Uses a fictional workspace built by demo/setup.sh; your own editor config stays in use.

Output demo/demo.gif
Require python3
Require fzf
Require rg
Require bat
Require delta

Set Shell bash
Set FontFamily "JetBrains Mono"
Set FontSize 15
Set Width 1400
Set Height 760
Set Padding 16
Set TypingSpeed 90ms
Set Theme { "name": "Solarized Osaka", "black": "#001419", "red": "#db302d", "green": "#849900", "yellow": "#b28500", "blue": "#268bd3", "magenta": "#d23681", "cyan": "#29a298", "white": "#fdf5e2", "brightBlack": "#063540", "brightRed": "#f55350", "brightGreen": "#b7f900", "brightYellow": "#ffbf00", "brightBlue": "#46acf5", "brightMagenta": "#f254a0", "brightCyan": "#2aeddd", "brightWhite": "#ffffff", "background": "#001419", "foreground": "#839395", "selection": "#1a6397", "cursor": "#839395" }

Hide
Type `export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share" XDG_STATE_HOME="$HOME/.local/state" XDG_CACHE_HOME="$HOME/.cache" TV="$PWD/trex_vision.py" D="$(cd "${TMPDIR:-/tmp}" && pwd -P)/trex-vision-demo"` Enter
Type `demo/setup.sh "$D" && export HOME="$D" PATH="$D/bin:$PATH" PS1='$ ' && cd && clear` Enter
Sleep 1s
Type `clear; python3 "$TV" changes demo` Enter
Sleep 2s
Show

Sleep 2s
Down
Sleep 1.5s
Down
Sleep 2s
Down
Sleep 2s
Enter
Sleep 3s
Type ":q"
Enter
Sleep 1.5s
Escape

Hide
Sleep 500ms
Type `clear; python3 "$TV" find demo` Enter
Sleep 2s
Show

Sleep 1.5s
Type "total"
Sleep 2s
Down
Sleep 1.5s
Down
Sleep 2s
Enter
Sleep 3s
Type ":q"
Enter
Sleep 1.5s
Escape
Sleep 500ms
