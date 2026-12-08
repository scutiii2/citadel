import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { useFilesStore } from '../stores/files'
import { usePlanStore } from '../stores/plan'
import PageStrip from './PageStrip.vue'

vi.mock('../api/PdfMergerClient')
vi.mock('../lib/pdfThumbs', () => ({ renderPage: vi.fn().mockResolvedValue(undefined), forgetDocument: vi.fn() }))

describe('PageStrip', () => {
  it('reads a pressed page, locks it and drags it after a short hold', async () => {
    vi.useFakeTimers()
    const pinia = createPinia()
    setActivePinia(pinia)
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add({ file_id: 'f_a', name: 'contract.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
    await nextTick()
    const wrapper = mount(PageStrip, { attachTo: document.body, global: { plugins: [pinia], stubs: { PagePreview: { props: ['label'], template: '<p class="preview">{{ label }}</p>' } } } })
    const item = (index: number) => wrapper.findAll('li')[index]!.element as HTMLElement
    const box = (x: number) => ({ left: x, right: x + 100, top: 0, bottom: 100, x, y: 0, width: 100, height: 100 }) as DOMRect
    vi.spyOn(item(0), 'getBoundingClientRect').mockReturnValue(box(0))
    vi.spyOn(item(1), 'getBoundingClientRect').mockReturnValue(box(200))
    vi.spyOn(item(0).parentElement!, 'getBoundingClientRect').mockReturnValue(box(0))
    const point = (type: string, x: number) => Object.assign(new Event(type, { bubbles: true }), { pointerId: 1, isPrimary: true, button: 0, clientX: x, clientY: 50 })

    await wrapper.findAll('li')[0]!.get('button.lock').trigger('click')
    expect(plan.locked.has('f_a:0')).toBe(true)

    item(0).dispatchEvent(point('pointerdown', 50))
    window.dispatchEvent(point('pointerup', 50))
    await nextTick()
    expect(wrapper.get('.preview').text()).toBe('contract p1')

    item(1).dispatchEvent(point('pointerdown', 250))
    vi.advanceTimersByTime(100)
    window.dispatchEvent(point('pointermove', 50))
    window.dispatchEvent(point('pointerup', 50))
    expect(plan.pages.map((p) => p.key)).toEqual(['f_a:1', 'f_a:0'])
    expect(document.querySelector('.hold-ghost')).toBeNull()
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('renders nothing without pages', () => {
    const pinia = createPinia()
    setActivePinia(pinia)

    const wrapper = mount(PageStrip, { global: { plugins: [pinia] } })

    expect(wrapper.find('section').exists()).toBe(false)
  })

  it('moves a page with Alt and arrow keys', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add({ file_id: 'f_a', name: 'contract.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
    await nextTick()

    const wrapper = mount(PageStrip, { global: { plugins: [pinia] } })
    const items = wrapper.findAll('li')
    expect(items[0]!.attributes('tabindex')).toBe('0')

    await items[0]!.trigger('keydown', { key: 'ArrowLeft', altKey: true })
    expect(plan.pages.map((p) => p.key)).toEqual(['f_a:0', 'f_a:1'])

    await items[0]!.trigger('keydown', { key: 'ArrowRight', altKey: true })
    expect(plan.pages.map((p) => p.key)).toEqual(['f_a:1', 'f_a:0'])

  })

  it('ignores Alt+Arrow that bubbles from a child element', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const files = useFilesStore()
    const plan = usePlanStore()
    files.add({ file_id: 'f_a', name: 'contract.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
    await nextTick()

    const wrapper = mount(PageStrip, { global: { plugins: [pinia] } })
    await wrapper.get('li figure').trigger('keydown', { key: 'ArrowRight', altKey: true })

    expect(plan.pages.map((p) => p.key)).toEqual(['f_a:0', 'f_a:1'])
  })
})
