import { expect, it } from 'vitest'
import { canonicalNavPrefs, canonicalPagePath } from './pagePaths'

it('preserves ordering, pinning and hiding for old downloader paths without duplicates', () => {
  const old = '/capabilities/video_downloader'
  const current = '/capabilities/media_downloader'
  expect(canonicalNavPrefs({ order: [old, '/', current], pinned: [old, current], hidden: [old] }))
    .toEqual({ order: [current, '/'], pinned: [current], hidden: [current] })
  expect(canonicalPagePath('/global')).toBe('/global')
})

it('merges the personal page positions and hides Brain only when both previous pages were hidden', () => {
  expect(canonicalNavPrefs({ order: ['/skills', '/global', '/notes'], pinned: ['/notes'], hidden: ['/skills'] }))
    .toEqual({ order: ['/brain', '/global'], pinned: ['/brain'], hidden: [] })
  expect(canonicalNavPrefs({ order: [], pinned: [], hidden: ['/skills', '/notes'] }).hidden).toEqual(['/brain'])
})
