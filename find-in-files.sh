#!/bin/sh
# Live "find in files" for the repository or multi-repo workspace a Rex pane works in, grouped
# by project. Arg: the pane's block id.
# --format turns sorted ripgrep output into "PATH<TAB>LINE<TAB>DISPLAY" rows for fzf, with one
# header row per project. Input lines "PATH:0:0:" are file or folder name matches.
PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$1" = "--format" ]; then
  esc=$(printf '\033')
  sed -E "s/^${esc}\[0m//; s/${esc}\[0m:${esc}\[0m/:/g" | awk -v e="$esc" '
  BEGIN {
    ws = ENVIRON["TV_WORKSPACE"]; single = ENVIRON["TV_NAME"]
    split("36 35 33 34 32 91", PAL, " ")
    for (i = 32; i < 127; i++) ORD[sprintf("%c", i)] = i
  }
  # Same color for a project name in every picker.
  function color(name,   i, h) {
    h = 0; for (i = 1; i <= length(name); i++) h += ORD[substr(name, i, 1)]
    return PAL[h % 6 + 1]
  }
  {
    i = index($0, ":"); path = substr($0, 1, i - 1); rest = substr($0, i + 1)
    i = index(rest, ":"); line = substr(rest, 1, i - 1); rest = substr(rest, i + 1)
    i = index(rest, ":"); text = substr(rest, i + 1); sub(/^[ \t]+/, "", text)
    proj = single; r = path
    if (ws == "1") { i = index(path, "/"); proj = substr(path, 1, i - 1); r = substr(path, i + 1) }
    name = r; dir = ""
    if (match(r, /.*\//)) { dir = substr(r, 1, RLENGTH - 1); name = substr(r, RLENGTH + 1) }
    k = split(dir, seg, "/"); if (k > 4) dir = seg[1] "/" seg[2] "/" seg[3] "/…/" seg[k]
    if (!(proj in seen)) { seen[proj] = 1; P[++pn] = proj }
    c = color(proj)
    if (line == "0") {
      names[proj]++
      row[proj, ++cnt[proj]] = sprintf("%s\t1\t%s[%sm▎%s[0m %s[1;36m%s%s[0m  %s[2m%s  (name)%s[0m", \
        path, e, c, e, e, name, e, e, dir, e)
      next
    }
    hits[proj]++
    row[proj, ++cnt[proj]] = sprintf("%s\t%s\t%s[%sm▎%s[0m %s[36m%s%s[2m:%s%s[0m  %s  %s[2m%s%s[0m", \
      path, line, e, c, e, e, name, e, line, e, text, e, dir, e)
    files[proj, path] = 1
  }
  END {
    for (pi = 1; pi <= pn; pi++) {
      p = P[pi]; nf = 0
      for (key in files) { split(key, kk, SUBSEP); if (kk[1] == p) nf++ }
      sum = ""
      if (names[p] > 0) sum = sprintf(" · %d name%s", names[p], (names[p] == 1 ? "" : "s"))
      if (hits[p] > 0) sum = sum sprintf(" · %d match%s in %d file%s", \
        hits[p], (hits[p] == 1 ? "" : "es"), nf, (nf == 1 ? "" : "s"))
      printf "\t\t%s[1;%sm▍%s%s[0m%s[2m%s%s[0m\n", e, color(p), p, e, e, sum, e
      for (j = 1; j <= cnt[p]; j++) print row[p, j]
    }
  }'
  exit 0
fi

root=$(sh "$(dirname "$0")/changed-files.sh" --root "$1")
if [ ! -d "$root" ]; then
  echo "No folder found for this pane."; sleep 1.5; exit 0
fi
cd "$root" || exit 1

# A root holding several repositories is a workspace: results are grouped by its repositories.
TV_WORKSPACE=0
[ -e .git ] || TV_WORKSPACE=1
TV_NAME=$(basename "$root")
export TV_WORKSPACE TV_NAME

RG="rg --column --line-number --no-heading --smart-case --sort path \
--max-columns 300 --max-columns-preview --color=always \
--colors path:none --colors line:none --colors column:none --colors match:fg:yellow --colors match:style:bold"
# File and folder names that match, listed before the content matches.
NAMES="rg --files --sort path </dev/null | rg --smart-case --color=never"
pick=$(fzf --ansi --disabled --layout=reverse --delimiter '\t' --with-nth 3 \
  --prompt 'Find > ' \
  --header "$(echo "$root" | sed "s|^$HOME|~|")   matches names and content   enter: open   ctrl-/: preview" \
  --bind "change:reload:sleep 0.15; [ -n {q} ] && { $NAMES -- {q} | head -100 | sed 's/\$/:0:0:/'; $RG -- {q} </dev/null; } | sh '$0' --format || true" \
  --bind 'ctrl-/:change-preview-window(down,75%|hidden|right,50%)' \
  --preview '[ -n {1} ] && bat --color=always --style=numbers --highlight-line {2} {1}' \
  --preview-window 'right,50%,+{2}+3/3,~3' < /dev/null)
[ -n "$(printf '%s' "$pick" | cut -f1)" ] || exit 0

file="$root/$(printf '%s' "$pick" | cut -f1)"
line=$(printf '%s' "$pick" | cut -f2)
project=$(git -C "$(dirname "$file")" rev-parse --show-toplevel 2>/dev/null || echo "$root")
studio="/Applications/Android Studio.app/Contents/MacOS/studio"
case "$file" in
  *.swift|*.m|*.h) xed --line "$line" "$file" ;;
  *) if ls "$project"/settings.gradle* >/dev/null 2>&1 && [ -x "$studio" ]; then
       nohup "$studio" --line "$line" "$file" >/dev/null 2>&1 &
     else
       open "$file"
     fi ;;
esac
