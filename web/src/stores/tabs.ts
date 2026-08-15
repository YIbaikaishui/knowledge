import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { PINNED_PATH, findNavItem, type NavLeaf } from '@/config/nav'

export type OpenTab = {
  path: string
  title: string
}

const pinnedTab: OpenTab = {
  path: PINNED_PATH,
  title: findNavItem(PINNED_PATH)?.title ?? 'Wiki 知识库',
}

export const useTabsStore = defineStore('tabs', () => {
  const tabs = ref<OpenTab[]>([{ ...pinnedTab }])

  const paths = computed(() => tabs.value.map((tab) => tab.path))

  function open(item: Pick<NavLeaf, 'path' | 'title'>) {
    if (!paths.value.includes(item.path)) {
      tabs.value.push({ path: item.path, title: item.title })
    }
  }

  function openPath(path: string) {
    const item = findNavItem(path)
    if (item) {
      open(item)
    }
  }

  /** Returns the path to navigate to when the closed tab was active. */
  function close(path: string): string | null {
    if (path === PINNED_PATH) {
      return null
    }
    const index = tabs.value.findIndex((tab) => tab.path === path)
    if (index === -1) {
      return null
    }
    tabs.value.splice(index, 1)
    const fallback = tabs.value[index] ?? tabs.value[index - 1] ?? tabs.value[0]
    return fallback?.path ?? PINNED_PATH
  }

  function closeOthers(keepPath: string) {
    tabs.value = tabs.value.filter((tab) => tab.path === PINNED_PATH || tab.path === keepPath)
  }

  function closeAll() {
    tabs.value = [{ ...pinnedTab }]
  }

  return { tabs, open, openPath, close, closeOthers, closeAll }
})
