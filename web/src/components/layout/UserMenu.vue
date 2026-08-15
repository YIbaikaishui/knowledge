<script setup lang="ts">
import { ChevronDown, LogOut } from '@lucide/vue'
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
        class="hover:bg-muted ml-1 flex h-8 cursor-pointer items-center gap-2 rounded-md pr-1.5 pl-2 transition-colors"
      >
        <span class="max-w-32 truncate text-sm">{{ shortName }}</span>
        <span
          class="bg-primary text-primary-foreground flex size-6 items-center justify-center rounded-full text-xs font-medium"
        >
          {{ initial }}
        </span>
        <ChevronDown class="text-muted-foreground size-3" />
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent>
      <div class="text-muted-foreground truncate px-2 py-1.5 text-xs">{{ displayName }}</div>
      <DropdownMenuItem @click="handleLogout">
        <LogOut class="size-4" />
        退出登录
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
