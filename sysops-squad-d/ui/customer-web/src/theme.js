// Theme resolution, in order of precedence:
//   1. the ?theme=light|dark query parameter (wins for this page load),
//   2. the choice persisted in localStorage by the header toggle,
//   3. the deployment default the nginx container exposes in /config.js (Helm global.ui.theme),
//   4. dark.
const STORAGE_KEY = 'sysops-theme'

const valid = (t) => (t === 'light' || t === 'dark' ? t : null)

export function resolveInitialTheme() {
  const fromQuery = valid(new URLSearchParams(window.location.search).get('theme'))
  if (fromQuery) return fromQuery
  let stored = null
  try {
    stored = valid(window.localStorage.getItem(STORAGE_KEY))
  } catch {
    stored = null
  }
  if (stored) return stored
  const fromConfig = valid(window.__SYSOPS_CONFIG__ && window.__SYSOPS_CONFIG__.theme)
  return fromConfig || 'dark'
}

export function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme)
}

export function persistTheme(theme) {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme)
  } catch {
    // storage may be unavailable; the toggle still works for this page
  }
}
