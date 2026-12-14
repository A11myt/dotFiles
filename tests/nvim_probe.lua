-- Sammler für tests/nvim_probe.py: wird per `--cmd luafile` VOR der Config geladen, öffnet nach dem Start
-- Beispieldateien (lädt ftplugins, LSP-/Treesitter-Specs), schreibt dann einen JSON-Bericht und beendet nvim.
--   NVIM_PROBE_OUT     Zieldatei des Berichts
--   NVIM_PROBE_DATEIEN Dateien zum Öffnen, durch Zeilenumbrüche getrennt
--   NVIM_PROBE_MS      Wartezeit je Schritt (Standard 400)
local bericht = { notify = {}, fehler = {} }
local warte = tonumber(vim.env.NVIM_PROBE_MS or "") or 400

local function merke_notify(orig)
  return function(msg, level, opts)
    table.insert(bericht.notify, { msg = tostring(msg), level = level or vim.log.levels.INFO })
    if orig then return orig(msg, level, opts) end
  end
end
vim.notify = merke_notify(vim.notify)

local function schreibe()
  local ok_lazy, lazy = pcall(require, "lazy")
  local plugins = {}
  if ok_lazy then
    local ok_git, git = pcall(require, "lazy.manage.git")
    for _, p in ipairs(lazy.plugins()) do
      local info = ok_git and p._.installed and git.info(p.dir) or nil
      plugins[#plugins + 1] = {
        name = p.name,
        url = p.url,
        installiert = p._.installed == true,
        geladen = p._.loaded ~= nil,
        commit = info and info.commit or nil,
        version = p.version and tostring(p.version) or nil,
      }
    end
    bericht.startzeit_ms = lazy.stats().startuptime
  end
  bericht.plugins = plugins
  bericht.colorscheme = vim.g.colors_name
  bericht.errmsg = vim.v.errmsg
  bericht.messages = vim.api.nvim_exec2("messages", { output = true }).output
  local f = assert(io.open(assert(vim.env.NVIM_PROBE_OUT), "w"))
  f:write(vim.json.encode(bericht))
  f:close()
  vim.cmd "qa!"
end

local dateien = vim.split(vim.env.NVIM_PROBE_DATEIEN or "", "\n", { trimempty = true })
local function naechste(i)
  if i > #dateien then return vim.defer_fn(schreibe, warte) end
  local ok, err = pcall(vim.cmd.edit, vim.fn.fnameescape(dateien[i]))
  if not ok then table.insert(bericht.fehler, ("%s: %s"):format(dateien[i], err)) end
  vim.defer_fn(function() naechste(i + 1) end, warte)
end

vim.api.nvim_create_autocmd("User", {
  pattern = "VeryLazy",
  once = true,
  -- snacks/noice ersetzen vim.notify beim Start – danach erneut einhängen
  callback = function() vim.schedule(function() vim.notify = merke_notify(vim.notify) end) end,
})
vim.api.nvim_create_autocmd("VimEnter", {
  once = true,
  callback = function() vim.defer_fn(function() naechste(1) end, warte) end,
})
