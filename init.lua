-- trex-vision: fzf pickers for the Rex terminal.
-- Load it from ~/.config/rex/init.lua with: require("trex-vision")

local dir = os.getenv("HOME") .. "/.config/rex/trex-vision/"

-- Opens a floating pane that runs one of this module's scripts for the focused pane.
local function float_picker(script)
  return function(ctx)
    local _, err = rex.session.new_layer{
      focus = true,
      bounds = { 0.05, 0.08, 0.9, 0.8 },
      layout = rex.layout.block{
        flavor = "com.superlogical.terminal.shell",
        options = { command = { "sh", dir .. script, ctx.block_id or "" } },
      },
    }
    if err then error(err, 0) end
  end
end

rex.action{
  name = "changed_files",
  title = "Changed Files",
  description = "Files the pane's Claude Code session edited, plus uncommitted files",
  run = float_picker("changed-files.sh"),
}
rex.bind("cmd+p", "changed_files")

rex.action{
  name = "find_in_files",
  title = "Find in Files",
  description = "Live ripgrep search in the pane's repository",
  run = float_picker("find-in-files.sh"),
}
rex.bind("shift+cmd+f", "find_in_files")
