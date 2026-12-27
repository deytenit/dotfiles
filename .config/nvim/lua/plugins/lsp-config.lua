--- Detect total system RAM in GB.
--- Supports Linux (/proc/meminfo) and macOS (sysctl).
local function get_total_ram_gb()
  local f = io.open("/proc/meminfo", "r")
  if f then
    local content = f:read("*a")
    f:close()
    local kb = content:match("MemTotal:%s+(%d+)")
    if kb then
      return math.floor(tonumber(kb) / 1024 / 1024)
    end
  end

  if vim.fn.executable("sysctl") == 1 then
    local result = vim.system({ "sysctl", "-n", "hw.memsize" }, { text = true }):wait()
    if result.code == 0 and result.stdout then
      local bytes = tonumber(vim.trim(result.stdout))
      if bytes then
        return math.floor(bytes / 1024 / 1024 / 1024)
      end
    end
  end

  return nil
end

--- min(max(4, total/2), 32) GB — diminishing returns, hard cap at 32 GB.
local function tsgo_memory_bytes()
  local total_gb = get_total_ram_gb()
  if not total_gb or total_gb == 0 then
    return 8 * 1024 * 1024 * 1024 -- 8 GB fallback
  end
  local limit_gb = math.max(4, math.min(math.floor(total_gb / 2), 32))
  return limit_gb * 1024 * 1024 * 1024
end

local TSGO_MEMORY_BYTES = tsgo_memory_bytes()

local function resolve_tsc_cmd(root_dir)
  local candidates = {}

  for _, bin in ipairs({ "tsc", "tsgo" }) do
    if root_dir then
      table.insert(candidates, vim.fs.joinpath(root_dir, "node_modules/.bin", bin))
    end
    table.insert(candidates, bin)
  end

  for _, cmd in ipairs(candidates) do
    if vim.fn.executable(cmd) == 1 then
      local out = vim.system({ cmd, "--version" }, { text = true }):wait()
      local version = vim.version.parse(out.stdout or "")
      if out.code == 0 and version ~= nil and version.major >= 7 then
        return cmd
      end
    end
  end
end

local function tsc_cmd(dispatchers, config)
  local cmd = resolve_tsc_cmd(config and config.root_dir) or "tsc"
  return vim.lsp.rpc.start({ cmd, "--lsp", "--stdio" }, dispatchers, {
    env = { GOMEMLIMIT = tostring(TSGO_MEMORY_BYTES) },
  })
end

-- Built-in `tsc` config in nvim-lspconfig handles filetypes, root_dir (incl. Deno exclusion), and inlayHints.
return {
  {
    "neovim/nvim-lspconfig",
    opts = {
      servers = {
        vtsls = false,
        tsc = {
          enabled = true,
          cmd = tsc_cmd,
          settings = {
            typescript = {
              preferences = {
                importModuleSpecifierEnding = "minimal",
                importModuleSpecifierPreference = "non-relative",
              },
            },
          },
        },
      },
    },
  },
}
