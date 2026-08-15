<script setup lang="ts">
import {
  BookOpen,
  Bot,
  ChevronDown,
  CircleUser,
  GitBranch,
  Key,
  Layers,
  LayoutDashboard,
  MessageSquare,
  Sparkles,
  Users,
} from '@lucide/vue'
import { computed, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { navEntries, type NavGroup, type NavIconName, type NavLeaf } from '@/config/nav'
import { useLayoutStore } from '@/stores/layout'
import { cn } from '@/lib/utils'

const icons: Record<NavIconName, Component> = {
  tasks: LayoutDashboard,
  assets: Layers,
  org: Users,
  members: CircleUser,
  agents: Bot,
  'api-keys': Key,
  wiki: BookOpen,
  'code-graph': GitBranch,
  skills: Sparkles,
  'chat-memory': MessageSquare,
}

const route = useRoute()
const router = useRouter()
const layout = useLayoutStore()

const collapsed = computed(() => layout.sidebarCollapsed)
const openGroups = ref<string[]>([])

function isGroup(entry: NavGroup | NavLeaf): entry is NavGroup {
  return entry.kind === 'group'
}

/** Keep the group holding the active route open, including on first paint. */
watch(
  () => route.path,
  (path) => {
    for (const entry of navEntries) {
      if (isGroup(entry) && entry.children.some((child) => child.path === path)) {
        if (!openGroups.value.includes(entry.name)) {
          openGroups.value.push(entry.name)
        }
      }
    }
  },
  { immediate: true },
)

function toggleGroup(name: string) {
  if (collapsed.value) {
    layout.toggleSidebar()
    if (!openGroups.value.includes(name)) {
      openGroups.value.push(name)
    }
    return
  }
  const index = openGroups.value.indexOf(name)
  if (index === -1) {
    openGroups.value.push(name)
  } else {
    openGroups.value.splice(index, 1)
  }
}

function go(item: NavLeaf) {
  void router.push(item.path)
}
</script>

<template>
  <aside
    :class="
      cn(
        'bg-sidebar text-sidebar-foreground flex h-full shrink-0 flex-col transition-[width] duration-200',
        collapsed ? 'w-16' : 'w-56',
      )
    "
  >
    <div class="flex h-12 shrink-0 items-center gap-2 overflow-hidden px-4">
      <span
        class="bg-sidebar-primary text-sidebar-primary-foreground flex size-6 shrink-0 items-center justify-center rounded text-xs font-bold"
        aria-hidden="true"
      >
        K
      </span>
      <span v-if="!collapsed" class="truncate text-[15px] font-semibold text-white">
        Knowledge Admin
      </span>
    </div>

    <nav class="scrollbar-thin flex-1 overflow-y-auto py-2" aria-label="主导航">
      <template v-for="entry in navEntries" :key="entry.name">
        <button
          v-if="!isGroup(entry)"
          type="button"
          :title="collapsed ? entry.title : undefined"
          :class="
            cn(
              'flex h-10 w-full cursor-pointer items-center gap-3 px-4 text-sm transition-colors',
              route.path === entry.path
                ? 'text-sidebar-primary bg-white/5'
                : 'hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
            )
          "
          @click="go(entry)"
        >
          <component :is="icons[entry.icon]" class="size-4 shrink-0" />
          <span v-if="!collapsed" class="truncate">{{ entry.title }}</span>
        </button>

        <template v-else>
          <button
            type="button"
            :title="collapsed ? entry.title : undefined"
            :aria-expanded="openGroups.includes(entry.name)"
            class="hover:bg-sidebar-accent hover:text-sidebar-accent-foreground flex h-10 w-full cursor-pointer items-center gap-3 px-4 text-sm transition-colors"
            @click="toggleGroup(entry.name)"
          >
            <component :is="icons[entry.icon]" class="size-4 shrink-0" />
            <template v-if="!collapsed">
              <span class="truncate">{{ entry.title }}</span>
              <ChevronDown
                :class="
                  cn(
                    'ml-auto size-3.5 shrink-0 transition-transform',
                    openGroups.includes(entry.name) && 'rotate-180',
                  )
                "
              />
            </template>
          </button>
          <div v-if="!collapsed && openGroups.includes(entry.name)" class="bg-black/20">
            <button
              v-for="child in entry.children"
              :key="child.path"
              type="button"
              :class="
                cn(
                  'flex h-9 w-full cursor-pointer items-center gap-3 pr-4 pl-11 text-left text-sm transition-colors',
                  route.path === child.path
                    ? 'text-sidebar-primary bg-white/5 font-medium'
                    : 'hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
                )
              "
              @click="go(child)"
            >
              <span class="truncate">{{ child.title }}</span>
              <span
                v-if="child.placeholder"
                class="ml-auto shrink-0 rounded-sm bg-white/10 px-1 text-[10px] leading-4"
              >
                待建
              </span>
            </button>
          </div>
        </template>
      </template>
    </nav>
  </aside>
</template>
