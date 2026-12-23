#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLUGIN_ROOT="${HOME}/.gemini/config/plugins/fin-studio"

npm --prefix "${REPO_ROOT}/ui" run build

mkdir -p "${PLUGIN_ROOT}/bin" "${PLUGIN_ROOT}/server" "${PLUGIN_ROOT}/ui" "${PLUGIN_ROOT}/assets" "${PLUGIN_ROOT}/skills/fin-research-planning"
rm -rf "${PLUGIN_ROOT}/server/fin_mcp"
cp -R "${REPO_ROOT}/src/fin_mcp" "${PLUGIN_ROOT}/server/fin_mcp"
cp "${REPO_ROOT}/ui/dist/app.html" "${PLUGIN_ROOT}/ui/app.html"
cp "${REPO_ROOT}/assets/logo.svg" "${PLUGIN_ROOT}/assets/logo.svg"
cp "${REPO_ROOT}/skills/fin-research-planning/SKILL.md" "${PLUGIN_ROOT}/skills/fin-research-planning/SKILL.md"
cp "${REPO_ROOT}/README.md" "${PLUGIN_ROOT}/README.md"
chmod +x "${PLUGIN_ROOT}/bin/fin-studio-mcp" 2>/dev/null || true

echo "Synced fin-studio plugin to ${PLUGIN_ROOT}"
