-- trex-vision: fzf pickers for the Rex terminal.
-- Load it from ~/.config/rex/init.lua with: require("trex-vision")

local script = os.getenv("HOME") .. "/.config/rex/trex-vision/trex_vision.py"

-- Opens a floating pane that runs a trex_vision.py command for the focused pane.
local function float_picker(command)
  return function(ctx)
    local _, err = rex.session.new_layer{
      focus = true,
      bounds = { 0.05, 0.08, 0.9, 0.8 },
      layout = rex.layout.block{
        flavor = "com.superlogical.terminal.shell",
        options = { command = { "/usr/bin/env", "python3", script, command, ctx.block_id or "" } },
      },
    }
    if err then error(err, 0) end
  end
end

rex.action{
  name = "changed_files",
  title = "Changed Files",
  description = "Files the pane's Claude Code session edited, plus uncommitted files",
  run = float_picker("changes"),
}
rex.bind("cmd+p", "changed_files")

rex.action{
  name = "find_in_files",
  title = "Find in Files",
  description = "Live ripgrep search in the pane's repository",
  run = float_picker("find"),
}
rex.bind("shift+cmd+f", "find_in_files")
