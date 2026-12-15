#!/bin/sh
# Writes the runtime config the page loads before the app starts. UI_THEME comes from the Helm
# value global.ui.theme (dark or light); API_BASE is the same-origin prefix the proxy serves.
theme="${UI_THEME:-dark}"
case "$theme" in
  light|dark) ;;
  *) echo "sysops: unknown UI_THEME '$theme', using dark"; theme=dark ;;
esac
api_base="${API_BASE:-/svc}"
cat > /usr/share/nginx/html/config.js <<JS
window.__SYSOPS_CONFIG__ = { theme: "${theme}", apiBase: "${api_base}" };
JS
echo "sysops: theme=${theme} apiBase=${api_base}"
