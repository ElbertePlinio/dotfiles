Edit the chezmoi source. Compose shared rules from `.chezmoitemplates/agents-shared*.md` and `agents-routing.md`. Keep client differences in adapters. Use `agent-config-sync` for validation and scoped deployment. Run `scripts/apply-guard.sh` before targeted applies. Full applies run it automatically.

For `dev-freshness`, inspect `dot_local/bin/executable_dev-freshness`. The daily timer discovers installed tools automatically. A checkout alone does not qualify. Local overrides live in `~/.config/dev-freshness/{extra,ignore}`.
