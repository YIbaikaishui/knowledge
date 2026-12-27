<script setup lang="ts">
import { ChevronsUpDown, LogOut, UserRound } from '@lucide/vue'
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAuth } from '@/composables/useAuth'

const { displayName, logout } = useAuth()
const router = useRouter()

const shortName = computed(() => displayName.value.split('@')[0] ?? displayName.value)
const initial = computed(() => shortName.value.slice(0, 1).toUpperCase())
const domain = computed(() => displayName.value.split('@')[1] ?? '')

function handleLogout() {
  logout()
  void router.push('/login')
}
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <button
        type="button"
        class="hover:bg-muted focus-visible:ring-ring/40 ml-1 flex h-9 cursor-pointer items-center gap-2 rounded-lg pr-1.5 pl-1.5 transition-colors outline-none focus-visible:ring-2"
      >
        <span
          class="from-primary to-[#6a7cff] text-primary-foreground flex size-7 items-center justify-center rounded-full bg-gradient-to-br text-xs font-semibold shadow-sm"
        >
          {{ initial }}
        </span>
        <span class="hidden min-w-0 flex-col items-start leading-tight sm:flex">
          <span class="max-w-32 truncate text-[13px] font-medium">{{ shortName }}</span>
          <span v-if="domain" class="text-muted-foreground max-w-32 truncate text-[10px]">
            {{ domain }}
          </span>
        </span>
        <ChevronsUpDown class="text-muted-foreground hidden size-3 sm:block" />
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" class="w-56">
      <div class="flex items-center gap-2 px-2 py-1.5">
        <span
          class="bg-primary/10 text-primary flex size-8 items-center justify-center rounded-full"
        >
          <UserRound class="size-4" />
        </span>
        <div class="min-w-0">
          <p class="truncate text-sm font-medium">{{ shortName }}</p>
          <p class="text-muted-foreground truncate text-xs">{{ displayName }}</p>
        </div>
      </div>
      <div class="bg-border my-1 h-px" aria-hidden="true" />
      <DropdownMenuItem @click="handleLogout">
        <LogOut class="size-4" />
        退出登录
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
