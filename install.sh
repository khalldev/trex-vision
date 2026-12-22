#!/bin/sh
# Installs trex-vision into Rex: links this checkout to ~/.config/rex/trex-vision,
# loads it from ~/.config/rex/init.lua and reloads the Rex config.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/rex"
target="$config_dir/trex-vision"
init="$config_dir/init.lua"

missing=""
for tool in rex python3 git fzf rg bat delta; do
  command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
done
if [ -n "$missing" ]; then
  echo "Missing tools:$missing"
  echo "Install them with Homebrew, for example: brew install fzf ripgrep bat git-delta"
  echo "python3 ships with the Xcode Command Line Tools: xcode-select --install"
  exit 1
fi

mkdir -p "$config_dir"
if [ "$here" != "$target" ]; then
  if [ -e "$target" ] && [ ! -L "$target" ]; then
    echo "$target already exists and is not a link. Move it away and run again."
    exit 1
  fi
  ln -sfn "$here" "$target"
fi

touch "$init"
grep -q 'require("trex-vision")' "$init" || printf '\nrequire("trex-vision")\n' >> "$init"

rex config check >/dev/null
rex config reload >/dev/null
echo "trex-vision installed. Cmd+P: changed files. Cmd+Shift+F: find in files."
