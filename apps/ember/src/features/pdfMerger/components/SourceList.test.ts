import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import { useFilesStore } from '../stores/files'
import * as api from '../api/PdfMergerClient'
import SourceList from './SourceList.vue'

vi.mock('../api/PdfMergerClient')

function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const files = useFilesStore()
  files.add({ file_id: 'f_a', name: 'a.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
  files.add({ file_id: 'f_b', name: 'b.pdf', kind: 'pdf', pages: 2, size: 1, expires_at: 0 })
  const wrapper = mount(SourceList, { global: { plugins: [pinia], stubs: {Teleport: true, ConfirmModal: {props:['open'], emits:['confirm'], template: `<button v-if="open" class="confirm-test" @click="$emit('confirm')">Confirm</button>`}} } })
  return { files, wrapper }
}

const ids = (files: ReturnType<typeof useFilesStore>) => files.sources.map((s) => s.info.file_id)

describe('SourceList', () => {
  it('moves a file with Alt and arrow keys, within bounds', async () => {
    const { files, wrapper } = setup()
    const rows = () => wrapper.findAll('li')

    await rows()[0]!.trigger('keydown', { key: 'ArrowUp', altKey: true })
    expect(ids(files)).toEqual(['f_a', 'f_b'])

    await rows()[0]!.trigger('keydown', { key: 'ArrowDown', altKey: true })
    expect(ids(files)).toEqual(['f_b', 'f_a'])
    expect(rows()[0]!.attributes('tabindex')).toBe('0')
  })

  it('ignores Alt+Arrow typed inside the range input', async () => {
    const { files, wrapper } = setup()

    await wrapper.get('li input').trigger('keydown', { key: 'ArrowDown', altKey: true })

    expect(ids(files)).toEqual(['f_a', 'f_b'])
  })

  it('filters pages, showing the range error only after the field is left', async () => {
    const { files, wrapper } = setup()
    const input = wrapper.get('input[aria-label="Pages to keep from a.pdf"]')
    await input.trigger('focus')
    await input.setValue('1-')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    await input.trigger('blur')
    expect(input.attributes('aria-describedby')).toBe(wrapper.get('[role="alert"]').attributes('id'))
    await input.setValue('2')
    expect(files.sources[0]!.pages).toEqual([1])
  })
  it('requires confirmation before deleting a source', async () => {
    vi.mocked(api.deleteFile).mockResolvedValue(undefined)
    const {files, wrapper} = setup()
    await wrapper.get('button[aria-label="Remove a.pdf"]').trigger('click')
    expect(api.deleteFile).not.toHaveBeenCalled()
    await wrapper.get('.confirm-test').trigger('click')
    await flushPromises()
    expect(api.deleteFile).toHaveBeenCalledWith('f_a')
    expect(ids(files)).toEqual(['f_b'])
  })

})
