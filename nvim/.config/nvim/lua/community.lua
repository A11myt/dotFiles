-- darknord.nvim ist Jasons eigener Fork von shaunsingh/nord.nvim (gleiches Modul `nord`, gleiche g:nord_*-Optionen).
-- Er ist nicht öffentlich erreichbar (Klonen braucht `gh auth login`). Auf einem frischen Rechner ohne Zugang
-- (oder in der Probe `tests/nvim_probe.py`) nimmt die Config das öffentliche Original, statt beim Start mit
-- „Too many rounds of missing plugins“ abzubrechen. Geprüft wird nur, solange darknord noch nicht installiert ist.
local function darknord_erreichbar()
  if vim.env.NVIM_NORD == "original" then return false end
  local data = vim.fn.stdpath "data" --[[@as string]]
  if (vim.uv or vim.loop).fs_stat(data .. "/lazy/darknord.nvim") then return true end
  if vim.env.NVIM_NORD == "darknord" then return true end
  vim.fn.system {
    "env", "GIT_TERMINAL_PROMPT=0", "timeout", "8",
    "git", "ls-remote", "--exit-code", "https://github.com/A11myt/darknord.nvim.git", "HEAD",
  }
  return vim.v.shell_error == 0
end
local darknord = darknord_erreichbar()
local nord_opts = {
  options = {
    g = {
      nord_contrast = true,
      nord_borders = false,
      nord_disable_background = false,
      nord_italic = false,
      nord_uniform_diff_background = true,
      nord_bold = false,
    },
  },
}

---@type LazySpec
return {
  "AstroNvim/astrocommunity",
  { import = "astrocommunity.pack.lua" },
  { import = "astrocommunity.bars-and-lines.smartcolumn-nvim" },
  { import = "astrocommunity.colorscheme.everforest" },
  { import = "astrocommunity.colorscheme.tokyonight-nvim" },
  { import = "astrocommunity.colorscheme.sonokai" },
  {
    "A11myt/darknord.nvim",
    cond = darknord,
    dependencies = { "AstroNvim/astrocore", opts = nord_opts },
  },
  {
    "shaunsingh/nord.nvim",
    cond = not darknord,
    dependencies = { "AstroNvim/astrocore", opts = nord_opts },
  },
  {
    "lukas-reineke/headlines.nvim",
    optional = true,
    opts = {
      markdown = {
        headline_highlights = {
          "Headline1",
          "Headline2",
          "Headline3",
          "Headline4",
          "Headline5",
          "Headline6",
        },
      },
    },
  },
  {
    "akinsho/bufferline.nvim",
    optional = true,
    opts = function(_, opts)
      return require("astrocore").extend_tbl(opts, {
        highlights = require("nord").bufferline.highlights({ italic = true, bold = true }),
        options = { separator_style = "thin" },
      })
    end,
  },
  {
    "lukas-reineke/virt-column.nvim",
    opts = {
      char = "│",

      -- virtcolumn = "120",
      -- highlight = "virtcolumn",
    },
  },
  { import = "astrocommunity.motion.harpoon" },
  { import = "astrocommunity.motion.hop-nvim" },

  { import = "astrocommunity.pack.java" },
  -- Java LSP, Debugging, Formatierung, Tools

  -- Optional, aber nice:
  -- { import = "astrocommunity.debugging.nvim-dap-ui" },
  -- UI für Debugging mit nvim-dap
  { import = "astrocommunity.debugging.nvim-dap-virtual-text" },
  -- Debugging-Variablen als Inline-Text
  { import = "astrocommunity.test.neotest" },
  -- Framework für Unit- und Integrationstests
}
