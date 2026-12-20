# Vicinae (Rainby)

Links the canonical Rainby dark and light themes into Vicinae's user theme directory:

- `~/.local/share/vicinae/themes/rainby-dark.toml` → `themes/rainby/powering/vicinae/rainby-dark.toml`
- `~/.local/share/vicinae/themes/rainby-light.toml` → `themes/rainby/powering/vicinae/rainby-light.toml`

## Theme Switching

Darkman switches Vicinae live when toggling between dark and light mode:

```bash
vicinae theme set rainby-dark
vicinae theme set rainby-light
```

`~/.config/vicinae/settings.json` is intentionally not tracked or symlinked here so Vicinae can manage its own runtime settings without being clobbered.
