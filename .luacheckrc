-- luacheck-Konfiguration für ./check.sh
-- hl  = Hyprland-Lua-API (hypr/, system/greetd/), vim = Neovim
std = "luajit"
globals = { "hl", "vim" }
max_line_length = false
unused_args = false
-- Matugen-Templates enthalten {{platzhalter}} und sind erst nach dem Rendern gültiges Lua
exclude_files = { "matugen/.config/matugen/templates/**" }
