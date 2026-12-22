-- Bar button for r4u. Needs r4u on PATH (the flake's Home Manager module puts it there).
barWidget.setGlyph("volume")
barWidget.setTooltip("Read4U\nclick: read selection (again to stop)\nright click: read clipboard\nmiddle click: stop")

local function r4u(arg)
  noctalia.runAsync({ "r4u", arg }, function(res)
    if res.exitCode ~= 0 then
      local err = noctalia.string.trim(res.stderr)
      noctalia.notifyError("Read4U", err ~= "" and err or ("r4u " .. arg .. " failed"))
    end
  end)
end

function onClick() r4u("sel") end
function onRightClick() r4u("clip") end
function onMiddleClick() r4u("stop") end
