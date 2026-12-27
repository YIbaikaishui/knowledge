<script setup lang="ts">
import {
  Bot,
  BookOpen,
  ChevronDown,
  CircleUser,
  GitBranch,
  Key,
  Layers,
  LayoutDashboard,
  MessageSquare,
  ScrollText,
  Sparkles,
  Users,
} from '@lucide/vue'
import { computed, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { APP_MARK, APP_NAME, APP_TAGLINE } from '@/config/brand'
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
        'bg-sidebar text-sidebar-foreground relative flex h-full shrink-0 flex-col transition-[width] duration-200 ease-out',
        collapsed ? 'w-[68px]' : 'w-60',
      )
    "
  >
    <!-- Brand -->
    <div class="flex h-16 shrink-0 items-center gap-3 px-4">
      <span
        class="from-sidebar-primary to-[#6a7cff] text-sidebar-primary-foreground flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-[13px] font-bold shadow-[0_6px_18px_-6px_rgba(127,155,255,0.8)]"
        aria-hidden="true"
      >
        {{ APP_MARK }}
      </span>
      <div v-if="!collapsed" class="min-w-0 leading-tight">
        <p class="truncate text-[15px] font-semibold tracking-tight text-white">
          {{ APP_NAME }}
        </p>
        <p class="truncate text-[11px] text-white/45">{{ APP_TAGLINE }}</p>
      </div>
    </div>

    <div class="px-3">
      <div class="h-px bg-white/8" />
    </div>

    <nav
      class="scrollbar-thin flex-1 overflow-x-hidden overflow-y-auto px-3 py-3"
      aria-label="主导航"
    >
      <template v-for="entry in navEntries" :key="entry.name">
        <!-- Single leaf entry (kept for config flexibility) -->
        <button
          v-if="!isGroup(entry)"
          type="button"
          :title="collapsed ? entry.title : undefined"
          :class="
            cn(
              'group flex h-10 w-full cursor-pointer items-center gap-3 rounded-lg px-2.5 text-sm transition-colors',
              route.path === entry.path
                ? 'bg-white/10 text-white'
                : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-white',
            )
          "
          @click="go(entry)"
        >
          <component :is="icons[entry.icon]" class="size-[18px] shrink-0" />
          <span v-if="!collapsed" class="truncate">{{ entry.title }}</span>
        </button>

        <template v-else>
          <!-- Expanded: the label above is the group toggle; do not repeat it as a row. -->
          <button
            v-if="!collapsed"
            type="button"
            :aria-expanded="openGroups.includes(entry.name)"
            class="group -mt-0.5 flex w-full cursor-pointer items-center justify-between rounded-md px-2.5 py-1 text-left transition-colors"
            @click="toggleGroup(entry.name)"
          >
            <span
              class="text-[11px] font-medium tracking-[0.14em] text-white/40 uppercase group-hover:text-white/60"
            >
              {{ entry.title }}
            </span>
            <ChevronDown
              :class="
                cn(
                  'size-3.5 shrink-0 text-white/30 transition-transform duration-200 group-hover:text-white/60',
                  openGroups.includes(entry.name) && 'rotate-180',
                )
              "
            />
          </button>
          <!-- Collapsed: the group becomes a divider + one icon per page. -->
          <div v-else class="my-2 flex flex-col items-center gap-1">
            <div class="h-px w-6 bg-white/10" :title="entry.title" aria-hidden="true" />
            <button
              v-for="child in entry.children"
              :key="child.path"
              type="button"
              :title="`${child.title}${child.caption ? ' · ' + child.caption : ''}`"
              :class="
                cn(
                  'flex size-9 cursor-pointer items-center justify-center rounded-lg transition-colors',
                  route.path === child.path
                    ? 'bg-white/10 text-white'
                    : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-white',
                  child.status === 'planned' && 'opacity-55 hover:opacity-80',
                )
              "
              @click="go(child)"
            >
              <component
                :is="icons[child.icon]"
                class="size-[18px]"
                :class="route.path === child.path ? 'text-sidebar-primary' : ''"
              />
            </button>
          </div>

          <div
            v-if="!collapsed && isGroup(entry) && openGroups.includes(entry.name)"
            class="mt-0.5 mb-1 flex flex-col gap-0.5"
          >
            <button
              v-for="child in entry.children"
              :key="child.path"
              type="button"
              :class="
                cn(
                  'group relative flex min-h-10 w-full cursor-pointer flex-col justify-center gap-0.5 rounded-lg py-1.5 pr-2.5 pl-3 text-left text-sm transition-colors',
                  route.path === child.path
                    ? 'bg-white/10 text-white'
                    : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-white',
                  child.status === 'planned' && 'opacity-55 hover:opacity-80',
                )
              "
              @click="go(child)"
            >
              <span class="flex min-w-0 items-center gap-2.5">
                <component
                  :is="icons[child.icon]"
                  class="size-[16px] shrink-0"
                  :class="route.path === child.path ? 'text-sidebar-primary' : ''"
                />
                <span class="truncate font-medium">{{ child.title }}</span>
                <span
                  v-if="child.status === 'planned'"
                  class="ml-auto shrink-0 rounded-full bg-white/8 px-1.5 py-px text-[10px] font-normal text-white/50"
                >
                  规划中
                </span>
              </span>
              <span
                v-if="child.caption"
                class="truncate pl-[26px] text-[11px] leading-tight text-white/35"
              >
                {{ child.caption }}
              </span>
              <span
                v-if="route.path === child.path"
                class="bg-sidebar-primary absolute top-1/2 left-0 h-5 w-[3px] -translate-y-1/2 rounded-r-full"
                aria-hidden="true"
              />
            </button>
          </div>
        </template>
      </template>
    </nav>

    <div class="px-3 pb-3">
      <div v-if="!collapsed" class="rounded-xl border border-white/8 bg-white/[0.04] p-3">
        <div class="flex items-center gap-2 text-[12px] font-medium text-white/85">
          <ScrollText class="size-3.5 text-sidebar-primary" />
          企业自建 · 私有化
        </div>
        <p class="mt-1 text-[11px] leading-relaxed text-white/40">
          数据留在你的 PostgreSQL，检索与记忆全链路可审计。
        </p>
      </div>
      <div v-else class="flex justify-center" title="企业自建 · 私有化">
        <ScrollText class="text-sidebar-primary size-4" />
      </div>
    </div>
  </aside>
</template>
