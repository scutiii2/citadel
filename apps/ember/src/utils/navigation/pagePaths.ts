import type { NavPrefs } from '../../api/navigation/NavPreferencesClient'

/** Keep saved sidebar choices attached to pages whose public URL changed. */
export function canonicalPagePath(path: string): string {
  if (path === '/notes' || path === '/skills') return '/brain'
  return path === '/capabilities/video_downloader' ? '/capabilities/media_downloader' : path
}

export function canonicalHiddenPaths(values: string[]): string[] {
  // Keep Brain visible if either of its old sections was visible.
  const bothHidden = values.includes('/notes') && values.includes('/skills')
  return [...new Set(values.filter(path => bothHidden || (path !== '/notes' && path !== '/skills')).map(canonicalPagePath))]
}

export function canonicalNavPrefs(prefs: NavPrefs): NavPrefs {
  const paths = (values: string[]) => [...new Set(values.map(canonicalPagePath))]
  const footer = paths(prefs.footer ?? [])
  return { order: paths(prefs.order), pinned: paths(prefs.pinned), hidden: canonicalHiddenPaths(prefs.hidden), ...(footer.length ? { footer } : {}) }
}
