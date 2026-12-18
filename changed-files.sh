#!/bin/sh
# Picker for files changed in a Rex pane's Claude session: edits from the session transcript
# plus uncommitted files in every git repo those edits touched.
# Usage: changed-files.sh BLOCK_ID | --root BLOCK_ID | --preview FILE
#   --root prints the repo the pane works in (newest Claude edit's repo, else the pane's folder).
PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
mode=list
[ "$1" = "--root" ] && { mode=root; shift; }

if [ "$1" = "--preview" ]; then
  f=$2
  d=$(cd "$(dirname "$f")" 2>/dev/null && git --no-pager diff HEAD -- "$f" 2>/dev/null)
  if [ -n "$d" ]; then
    printf '%s\n' "$d" | delta --paging=never --width="${FZF_PREVIEW_COLUMNS:-100}" --file-style=omit \
      --line-numbers --hunk-header-style=omit
  elif [ -f "$f" ]; then
    bat --color=always --style=numbers,changes --paging=never "$f"
  else
    echo "(deleted)"
  fi
  exit 0
fi

record=$(rex block call -b "$1" program_resume_records 2>/dev/null \
  | jq -c '[.records[]? | select(.program=="claude")][-1] // empty')
uuid=$(printf '%s' "$record" | jq -r '.command as $c | ($c | index("--resume")) as $i
  | if $i then $c[$i+1] else empty end')
transcripts=$(find "$HOME/.claude/projects" -path "*${uuid:-none}*" -name '*.jsonl' 2>/dev/null)

edits=""
cwd=$(printf '%s' "$record" | jq -r '.cwd // empty')
if [ -n "$transcripts" ]; then
  edits=$(printf '%s\n' "$transcripts" | xargs cat | jq -r 'select(.type=="assistant")
    | .message.content[]? | select(.type=="tool_use" and (.name|test("^(Edit|Write|MultiEdit|NotebookEdit)$")))
    | .input.file_path // .input.notebook_path // empty' 2>/dev/null | tail -r)
  main=$(printf '%s\n' "$transcripts" | grep -v /subagents/ | head -1)
  last_cwd=$(jq -r '.cwd // empty' "$main" 2>/dev/null | tail -1)
  [ -n "$last_cwd" ] && cwd="$last_cwd"
fi
# No Claude session in this pane: fall back to the pane's own directory.
if [ -z "$cwd" ]; then
  cwd=$(rex block call -b "$1" pwd 2>/dev/null | jq -r '.pwd // empty' | sed -E 's|^file://[^/]*||')
fi

roots=$(printf '%s\n%s\n' "$cwd" "$edits" | grep . | while IFS= read -r x; do
  [ -d "$x" ] && echo "$x" || dirname "$x"; done | awk '!seen[$0]++' \
  | while IFS= read -r d; do git -C "$d" rev-parse --show-toplevel 2>/dev/null || true; done \
  | awk '!seen[$0]++')

if [ "$mode" = root ]; then
  for x in $edits "$cwd"; do
    r=$(git -C "$([ -d "$x" ] && echo "$x" || dirname "$x")" rev-parse --show-toplevel 2>/dev/null) \
      && { echo "$r"; exit 0; }
  done
  echo "$cwd"; exit 0
fi

# Rows: "KIND<TAB>STATUS<TAB>ABS_PATH". Git rows first so the awk below knows each file's state.
rows=$(
  for root in $roots; do
    git -C "$root" status --porcelain --untracked-files=all | grep -v '/$' \
      | awk -v r="$root" '{ s=substr($0,1,2); p=substr($0,4); sub(/.* -> /,"",p); gsub(/"/,"",p);
          print "git\t" s "\t" r "/" p }'
    git -C "$root" diff HEAD --numstat 2>/dev/null \
      | awk -F'\t' -v r="$root" '{ p=$3; sub(/.*=> /,"",p); gsub(/[{}]/,"",p); print "num\t" $1 "\t" $2 "\t" r "/" p }'
    git -C "$root" ls-files --others --exclude-standard | while IFS= read -r u; do
      [ -f "$root/$u" ] && printf 'num\t%s\t0\t%s/%s\n' "$(wc -l < "$root/$u" | tr -d ' ')" "$root" "$u"
    done
  done
  printf '%s\n' "$edits" | grep . | awk '{ print "edit\t\t" $0 }'
)

list=$(printf '%s\n' "$rows" | ROOTS="$roots" awk -F'\t' -v home="$HOME" '
  BEGIN { n = split(ENVIRON["ROOTS"], R, "\n") }
  function rel(p,   i, best) {
    best = ""
    for (i = 1; i <= n; i++) if (index(p, R[i] "/") == 1 && length(R[i]) > length(best)) best = R[i]
    if (best != "") return substr(p, length(best) + 2)
    if (index(p, home) == 1) p = "~" substr(p, length(home) + 1)
    return p
  }
  $1 == "num"  { add[$4] = $2; del[$4] = $3; next }
  $1 == "git"  { st[$3] = $2; if (!($3 in seen)) { seen[$3] = 1; order[++m] = $3 }; next }
  $1 == "edit" { ed[$3] = 1; if (!($3 in seen)) { seen[$3] = 1; order[++m] = $3 } }
  END {
    # Claude edits first (newest first), then the remaining uncommitted files.
    for (pass = 1; pass <= 2; pass++) for (i = 1; i <= m; i++) {
      p = order[i]; if ((pass == 1) != (p in ed)) continue
      s = (p in st) ? st[p] : ""; gsub(/ /, "", s)
      if (s == "")         tag = "\033[2m✓\033[0m"
      else if (s ~ /D/)    tag = "\033[31mD\033[0m"
      else if (s ~ /\?|A/) tag = "\033[32m+\033[0m"
      else                 tag = "\033[33mM\033[0m"
      who = (p in ed) ? "\033[35m●\033[0m" : " "
      r = rel(p); f = r; d = ""
      if (match(r, /.*\//)) { d = substr(r, 1, RLENGTH - 1); f = substr(r, RLENGTH + 1) }
      k = split(d, seg, "/")
      if (k > 4) d = seg[1] "/" seg[2] "/" seg[3] "/…/" seg[k]
      a = (p in add) ? "+" add[p] : ""; x = (p in del) ? "-" del[p] : ""
      if (a == "+-") a = "bin"; if (x == "--" || x == "-0") x = ""
      printf "%s\t%s %s \033[32m%6s\033[0m \033[31m%5s\033[0m  %s  \033[2m%s\033[0m\n", p, who, tag, a, x, f, d
    }
  }')

if [ -z "$list" ]; then
  echo "No changed files found for this pane."; sleep 1.5; exit 0
fi

header=$(printf '%s\n' "$roots" | sed "s|^$HOME|~|" | paste -sd ' ' -)
printf '%s\n' "$list" | fzf -m --ansi --layout=reverse --delimiter '\t' --with-nth 2 \
  --prompt 'Changes > ' \
  --header "● Claude  M modified  + new  D deleted  ✓ committed   $header" \
  --preview "sh '$0' --preview {1}" --preview-window 'right,55%' \
  | cut -f1 | while IFS= read -r f; do [ -e "$f" ] && open "$f"; done
