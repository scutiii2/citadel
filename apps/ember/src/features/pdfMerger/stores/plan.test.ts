import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import * as api from '../api/PdfMergerClient'
import { ApiError } from '../../../api/http'
import { type FileInfo, type JobEvent } from '../api/pdfMergerTypes'
import type { PageItem } from '../lib/segments'
import { useAuthStore } from '../../../stores/auth'
import { useFilesStore } from './files'
import { usePlanStore } from './plan'

vi.mock('../api/PdfMergerClient')

function info(id: string, pages: number, kind: 'pdf' | 'image' = 'pdf'): FileInfo {
  return { file_id: id, name: `${id}.${kind === 'pdf' ? 'pdf' : 'jpg'}`, kind, pages, size: 10, expires_at: 0 }
}

const keys = (items: PageItem[]) => items.map((i) => i.key)

describe('plan store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('follows source order until a page is moved by hand', async () => {
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('f_a', 2))
    files.add(info('f_b', 1))
    await nextTick()
    expect(keys(plan.pages)).toEqual(['f_a:0', 'f_a:1', 'f_b:0'])

    files.moveSource(1, 0)
    await nextTick()
    expect(keys(plan.pages)).toEqual(['f_b:0', 'f_a:0', 'f_a:1'])

    plan.movePage(2, 0)
    expect(plan.manualOrder).toBe(true)
    files.setRange('f_a', '1')
    await nextTick()
    expect(keys(plan.pages)).toEqual(['f_b:0', 'f_a:0'])

    plan.regenerate()
    expect(plan.manualOrder).toBe(false)
    expect(keys(plan.pages)).toEqual(['f_b:0', 'f_a:0'])
  })

  it('builds segments with image fit and rotation', async () => {
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('f_a', 3))
    files.add(info('f_img', 1, 'image'))
    files.setFit('f_img', 'fill')
    files.rotate('f_a')
    await nextTick()

    expect(plan.segments).toEqual([
      { file_id: 'f_a', pages: '1-3', rotate: 90, fit: null },
      { file_id: 'f_img', pages: null, rotate: 0, fit: 'fill' },
    ])
  })

  it('cannot merge with no pages or with a range error', async () => {
    const files = useFilesStore()
    const plan = usePlanStore()
    expect(plan.canMerge).toBe(false)

    files.add(info('f_a', 2))
    await nextTick()
    expect(plan.canMerge).toBe(true)

    files.setRange('f_a', 'x')
    expect(plan.canMerge).toBe(false)
  })

  it('cleans up output options in the plan', () => {
    const plan = usePlanStore()
    plan.output.filename = '  '
    plan.output.title = '  Package '
    plan.output.author = ''

    expect(plan.buildPlan().output).toMatchObject({ filename: 'merged.pdf', title: 'Package', author: null })
  })

  it('merges and records progress and the result', async () => {
    vi.mocked(api.startMerge).mockResolvedValue({ job_id: 'j_1' })
    vi.mocked(api.watchJob).mockImplementation((_jobId: string, onEvent: (event: JobEvent) => void) => {
      onEvent({ type: 'progress', done: 1, total: 2 })
      onEvent({ type: 'done', file_id: 'f_r', name: 'merged.pdf', pages: 2, size: 99, expires_at: 0, download_url: 'u' })
      return () => {}
    })
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('f_a', 2))
    await nextTick()

    await plan.merge()

    expect(api.watchJob).toHaveBeenCalledWith('j_1', expect.any(Function))
    expect(plan.status).toBe('done')
    expect(plan.progress).toEqual({ done: 1, total: 2 })
    expect(plan.result).toEqual({ file_id: 'f_r', name: 'merged.pdf', pages: 2, size: 99, expires_at: 0, download_url: 'u' })
  })

  it('shows the server message when the merge is refused', async () => {
    vi.mocked(api.startMerge).mockRejectedValue(new ApiError(422, 'Segment 1 (a.pdf): bad.', 'invalid_range'))
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('f_a', 2))
    await nextTick()

    await plan.merge()

    expect(plan.status).toBe('error')
    expect(plan.error).toBe('Segment 1 (a.pdf): bad.')
  })

  it('shows job errors', async () => {
    vi.mocked(api.startMerge).mockResolvedValue({ job_id: 'j_1' })
    vi.mocked(api.watchJob).mockImplementation((_jobId: string, onEvent: (event: JobEvent) => void) => {
      onEvent({ type: 'error', code: 'merge_timeout', message: 'Too slow.' })
      return () => {}
    })
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('f_a', 2))
    await nextTick()

    await plan.merge()

    expect(plan.status).toBe('error')
    expect(plan.error).toBe('Too slow.')
  })
  it('ignores a merge started for a previous account', async () => {
    let resolve!: (value: {job_id: string}) => void
    vi.mocked(api.startMerge).mockReturnValueOnce(new Promise(r => {resolve = r}))
    vi.mocked(api.watchJob).mockClear()
    const auth = useAuthStore()
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add(info('old', 2)); await nextTick()
    const merging = plan.merge()
    auth.account = {id: 2} as NonNullable<typeof auth.account>
    resolve({job_id:'old-job'}); await merging
    expect(api.watchJob).not.toHaveBeenCalled()
    expect(plan.result).toBeNull()
    expect(plan.status).toBe('idle')
    expect(plan.pages).toEqual([])
  })

})

describe('locked pages', () => {
  it('keep their position when the order is regenerated, and do not follow source moves', async () => {
    setActivePinia(createPinia())
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add({ file_id: 'a', name: 'a.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
    files.add({ file_id: 'b', name: 'b.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
    await nextTick()
    const keys = () => plan.pages.map((page) => page.key)
    expect(plan.canRegenerate).toBe(false)
    plan.toggleLock('a:1')
    files.moveSource(1, 0)
    await nextTick()
    expect(keys()).toEqual(['a:0', 'a:1', 'b:0', 'b:1'])
    plan.regenerate()
    expect(keys()).toEqual(['b:0', 'a:1', 'b:1', 'a:0'])
    expect(plan.canRegenerate).toBe(false)
    plan.toggleLock('a:1')
    plan.regenerate()
    expect(keys()).toEqual(['b:0', 'b:1', 'a:0', 'a:1'])
    expect(plan.manualOrder).toBe(false)
  })
})
