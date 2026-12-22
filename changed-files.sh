#!/bin/sh
# Picker for files changed in a Rex pane's Claude session: edits from the session transcript
# plus uncommitted files, grouped by repository.
# Usage: changed-files.sh BLOCK_ID | --root BLOCK_ID | --preview TARGET
#   --root prints the folder to search: the workspace around the pane's repository (a folder
#   holding 2 to 6 repositories, such as a multi-repo worktree), else the repository, else the
#   pane's folder.
PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
mode=list
[ "$1" = "--root" ] && { mode=root; shift; }

# Prints the folder holding repository $1 when that folder holds 2 to 6 repositories.
workspace_of() {
  parent=$(dirname "$1"); n=0
  for d in "$parent"/*/; do [ -e "${d}.git" ] && n=$((n + 1)); done
  [ "$n" -ge 2 ] && [ "$n" -le 6 ] && echo "$parent"
  return 0
}

if [ "$1" = "--preview" ]; then
  t=$2
  case "$t" in
    "") exit 0 ;;
    repo:*)
      r=${t#repo:}
      git -C "$r" -c color.ui=always status -sb | head -1
      echo
      git -C "$r" diff HEAD --color=always --stat="${FZF_PREVIEW_COLUMNS:-100}" 2>/dev/null
      exit 0 ;;
  esac
  d=$(cd "$(dirname "$t")" 2>/dev/null && git --no-pager diff HEAD -- "$t" 2>/dev/null)
  if [ -n "$d" ]; then
    printf '%s\n' "$d" | delta --paging=never --width="${FZF_PREVIEW_COLUMNS:-100}" \
      --file-style=omit --line-numbers \
      --hunk-header-style='line-number syntax' --hunk-header-decoration-style='blue box'
  elif [ -f "$t" ]; then
    bat --color=always --style=numbers,changes --paging=never "$t"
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

if [ "$mode" = root ]; then
  for x in $edits "$cwd"; do
    r=$(git -C "$([ -d "$x" ] && echo "$x" || dirname "$x")" rev-parse --show-toplevel 2>/dev/null) \
      || continue
    ws=$(workspace_of "$r"); echo "${ws:-$r}"; exit 0
  done
  echo "$cwd"; exit 0
fi

# Repositories of the edits and the session folder, plus their workspace siblings.
repos=$(printf '%s\n%s\n' "$edits" "$cwd" | grep . | while IFS= read -r x; do
  [ -d "$x" ] && echo "$x" || dirname "$x"; done | awk '!seen[$0]++' \
  | while IFS= read -r d; do git -C "$d" rev-parse --show-toplevel 2>/dev/null || true; done \
  | awk '!seen[$0]++' | while IFS= read -r r; do
    echo "$r"
    ws=$(workspace_of "$r")
    [ -n "$ws" ] && for d in "$ws"/*/; do [ -e "${d}.git" ] && echo "${d%/}"; done
  done | awk '!seen[$0]++')

# Group label per repository: "PATH<TAB>NAME<TAB>CONTEXT". CONTEXT names the worktree or
# workspace folder, so two checkouts of one repository stay apart.
labels=$(for r in $repos; do
  ctx=""
  if [ -n "$(workspace_of "$r")" ] || [ -f "$r/.git" ]; then
    ctx=$(basename "$(dirname "$r")")
    [ "$ctx" = worktrees ] && ctx=worktree
  fi
  printf '%s\t%s\t%s\n' "$r" "$(basename "$r")" "$ctx"
done)

# Rows: "KIND<TAB>...<TAB>ABS_PATH". Git rows first so the awk below knows each file's state.
rows=$(
  for root in $repos; do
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

list=$(printf '%s\n' "$rows" | LABELS="$labels" awk -F'\t' -v home="$HOME" '
  BEGIN {
    n = split(ENVIRON["LABELS"], L, "\n")
    for (i = 1; i <= n; i++) { split(L[i], lf, "\t"); R[i] = lf[1]; NAME[lf[1]] = lf[2]; CTX[lf[1]] = lf[3] }
    split("36 35 33 34 32 91", PAL, " ")
    for (i = 32; i < 127; i++) ORD[sprintf("%c", i)] = i
  }
  function repo_of(p,   i, best) {
    best = ""
    for (i = 1; i <= n; i++) if (index(p, R[i] "/") == 1 && length(R[i]) > length(best)) best = R[i]
    return best
  }
  # Same color for a project name in every picker.
  function color(name,   i, h) {
    h = 0; for (i = 1; i <= length(name); i++) h += ORD[substr(name, i, 1)]
    return PAL[h % 6 + 1]
  }
  $1 == "num"  { add[$4] = $2; del[$4] = $3; next }
  $1 == "git"  { st[$3] = $2; if (!($3 in seen)) { seen[$3] = 1; order[++m] = $3 }; next }
  $1 == "edit" { ed[$3] = 1; if (!($3 in seen)) { seen[$3] = 1; order[++m] = $3 } }
  END {
    # Claude edits first (newest first), then the other uncommitted files; groups in order of first file.
    for (pass = 1; pass <= 2; pass++) for (i = 1; i <= m; i++) {
      p = order[i]; if ((pass == 1) != (p in ed)) continue
      g = repo_of(p)
      if (!(g in gseen)) { gseen[g] = 1; G[++gn] = g }
      item[g, ++cnt[g]] = p
      if (p in add && add[p] != "-") { gadd[g] += add[p]; gdel[g] += del[p] }
    }
    for (gi = 1; gi <= gn; gi++) {
      g = G[gi]
      name = (g == "") ? "other files" : NAME[g]
      c = color(name)
      ctx = (g != "" && CTX[g] != "") ? " · " CTX[g] : ""
      stats = (gadd[g] + gdel[g] > 0) ? sprintf("  \033[32m+%d\033[0m \033[31m-%d\033[0m", gadd[g], gdel[g]) : ""
      printf "%s\t\033[1;%sm▍%s\033[0m\033[2m%s · %d file%s\033[0m%s\n", \
        (g == "" ? "" : "repo:" g), c, name, ctx, cnt[g], (cnt[g] == 1 ? "" : "s"), stats
      for (j = 1; j <= cnt[g]; j++) {
        p = item[g, j]
        s = (p in st) ? st[p] : ""; gsub(/ /, "", s)
        if (s == "")         tag = "\033[2m✓\033[0m"
        else if (s ~ /D/)    tag = "\033[31mD\033[0m"
        else if (s ~ /\?|A/) tag = "\033[32m+\033[0m"
        else                 tag = "\033[33mM\033[0m"
        who = (p in ed) ? "\033[35m●\033[0m" : " "
        r = (g == "") ? p : substr(p, length(g) + 2)
        if (g == "" && index(r, home) == 1) r = "~" substr(r, length(home) + 1)
        f = r; d = ""
        if (match(r, /.*\//)) { d = substr(r, 1, RLENGTH - 1); f = substr(r, RLENGTH + 1) }
        k = split(d, seg, "/")
        if (k > 4) d = seg[1] "/" seg[2] "/" seg[3] "/…/" seg[k]
        a = (p in add) ? "+" add[p] : ""; x = (p in del) ? "-" del[p] : ""
        if (a == "+-") a = "bin"; if (x == "--" || x == "-0") x = ""
        printf "%s\t\033[%sm▎\033[0m %s %s \033[32m%6s\033[0m \033[31m%5s\033[0m  %s  \033[2m%s\033[0m\n", \
          p, c, who, tag, a, x, f, d
      }
    }
  }')

if [ -z "$list" ]; then
  echo "No changed files found for this pane."; sleep 1.5; exit 0
fi

printf '%s\n' "$list" | fzf -m --ansi --layout=reverse --delimiter '\t' --with-nth 2 \
  --prompt 'Changes > ' \
  --header '● Claude  M modified  + new  D deleted  ✓ committed   ctrl-/: preview size' \
  --preview "sh '$0' --preview {1}" --preview-window 'right,60%' \
  --bind 'ctrl-/:change-preview-window(down,75%|hidden|right,60%)' \
  | cut -f1 | while IFS= read -r f; do [ -e "$f" ] && open "$f"; done
