-- https://wiki.hypr.land/Configuring/Start/

require("envvars")
require("autostart")
require("monitors")   -- Arbeitsflächen 2/3 folgen externen Monitoren (Hotplug), Profile per `bildschirm`
require("layout")
require("keybinds")
require("rules")

-- monitors
local hw = require("hw")   -- Hardware aus hwprofil (eingebauter Bildschirm, GPU)
if hw.has("thinkpad") then  -- T470: Panel und Dock-Anschlüsse fest
    hl.monitor({ output = hw.bildschirm_intern, mode = "1920x1080@60", position = "0x0", scale = 1 })
elseif hw.bildschirm_intern ~= "" then   -- anderer Laptop: eigenes Panel links, beste Auflösung
    hl.monitor({ output = hw.bildschirm_intern, mode = "preferred", position = "0x0", scale = 1 })
end
-- externe (Port-Namen wechseln je nach Dock: DP-3, DP-4, HDMI-A-2 …): beste Auflösung, rechts anfügen.
-- Feste Anordnungen je Monitor-Kombination stehen als Profile in bildschirme.toml (`bildschirm --help`);
-- das aktive Profil gilt ab hier und überschreibt diese Grundregeln.
-- Arbeitsflächen 2/3 verteilt monitors.lua nach Position, nicht nach Namen.
hl.monitor({ output = "", mode = "preferred", position = "auto-right", scale = 1 })
require("monitors").profil_laden()

-- input
hl.config({
    ["input.kb_layout"]            = "us",
    ["input.kb_options"]           = "caps:escape",
    ["input.follow_mouse"]         = 1,
    ["input.sensitivity"]          = 0,
    ["input.touchpad.natural_scroll"] = false,
})

hl.device({
    name        = "epic-mouse-v1",
    sensitivity = -0.5,
})
