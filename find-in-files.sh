#!/bin/sh
# Live "find in files" for the repo a Rex pane works in. Arg: the pane's block id.
# --format turns ripgrep output into "PATH<TAB>LINE<TAB>DISPLAY" rows for fzf.
PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$1" = "--format" ]; then
  esc=$(printf '\033')
  sed -E "s/^${esc}\[0m//; s/${esc}\[0m:${esc}\[0m/:/g" | awk -v e="$esc" '{
    i = index($0, ":"); path = substr($0, 1, i - 1); rest = substr($0, i + 1)
    i = index(rest, ":"); line = substr(rest, 1, i - 1); rest = substr(rest, i + 1)
    i = index(rest, ":"); text = substr(rest, i + 1); sub(/^[ \t]+/, "", text)
    name = path; dir = ""
    if (match(path, /.*\//)) { dir = substr(path, 1, RLENGTH - 1); name = substr(path, RLENGTH + 1) }
    k = split(dir, seg, "/"); if (k > 4) dir = seg[1] "/" seg[2] "/" seg[3] "/…/" seg[k]
    printf "%s\t%s\t%s[36m%s%s[2m:%s%s[0m  %s  %s[2m%s%s[0m\n", path, line, e, name, e, line, e, text, e, dir, e
  }'
  exit 0
fi

root=$(sh "$(dirname "$0")/changed-files.sh" --root "$1")
if [ ! -d "$root" ]; then
  echo "No folder found for this pane."; sleep 1.5; exit 0
fi
cd "$root" || exit 1

RG="rg --column --line-number --no-heading --smart-case --max-columns 300 --max-columns-preview --color=always \
--colors path:none --colors line:none --colors column:none --colors match:fg:yellow --colors match:style:bold"
pick=$(fzf --ansi --disabled --layout=reverse --delimiter '\t' --with-nth 3 \
  --prompt 'Find > ' \
  --header "$(echo "$root" | sed "s|^$HOME|~|")   enter: open at line" \
  --bind "change:reload:sleep 0.15; [ -n {q} ] && $RG -- {q} | sh '$0' --format || true" \
  --preview 'bat --color=always --style=numbers --highlight-line {2} {1}' \
  --preview-window 'right,50%,+{2}+3/3,~3' < /dev/null)
[ -n "$pick" ] || exit 0

file="$root/$(printf '%s' "$pick" | cut -f1)"
line=$(printf '%s' "$pick" | cut -f2)
studio="/Applications/Android Studio.app/Contents/MacOS/studio"
case "$file" in
  *.swift|*.m|*.h) xed --line "$line" "$file" ;;
  *) if ls "$root"/settings.gradle* >/dev/null 2>&1 && [ -x "$studio" ]; then
       nohup "$studio" --line "$line" "$file" >/dev/null 2>&1 &
     else
       open "$file"
     fi ;;
esac
