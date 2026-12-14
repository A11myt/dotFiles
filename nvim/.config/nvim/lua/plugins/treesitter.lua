---@type LazySpec
return {
  "nvim-treesitter/nvim-treesitter",
  opts = {
    ensure_installed = {
      "lua",
      "vim",
      "json",
      "html",
      "markdown",
      "typescript",
      "tsx",
      "astro",
      "javascript",
      "go",
      "css", -- add more arguments for adding more treesitter parsers
    },
    auto_install = vim.env.NVIM_PROBE == nil, -- Probe (tests/nvim_probe.py): keine Parser kompilieren
    highlight = { enable = true },
    indent = { enable = true }, -- optional: experimentell
  },
}
