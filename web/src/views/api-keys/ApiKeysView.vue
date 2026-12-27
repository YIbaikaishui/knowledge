<script setup lang="ts">
import { CheckCircle2, KeyRound, Plus, RefreshCw, ShieldCheck, Trash2 } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import PageHeader from '@/components/console/PageHeader.vue'
import StatStrip, { type StatItem } from '@/components/console/StatStrip.vue'
import SystemStatus from '@/components/console/SystemStatus.vue'
import ApiKeyCreateDialog from '@/components/api-keys/ApiKeyCreateDialog.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useApiKeys } from '@/composables/useApiKeys'
import { apiErrorMessage } from '@/lib/api-error'
import { formatDateTime } from '@/lib/format'
import type { ApiKeyCreated, ApiKeyRead } from '@/types/api-key'

const { keys, loading, error, load, create, revoke } = useApiKeys()

const usedCount = computed(() => keys.value.filter((key) => key.last_used_at).length)
const keyStats = computed<StatItem[]>(() => [
  {
    label: '有效 Key',
    value: keys.value.length,
    hint: '吊销后立即 401',
    tone: 'primary',
    icon: KeyRound,
  },
  {
    label: '已使用',
    value: usedCount.value,
    hint: keys.value.length ? `${keys.value.length - usedCount.value} 个未使用` : '暂无 Key',
    tone: 'emerald',
    icon: CheckCircle2,
  },
  {
    label: '存储方式',
    value: 'SHA-256',
    hint: '仅存摘要 + 8 位前缀',
    tone: 'violet',
    icon: ShieldCheck,
  },
  {
    label: '认证头',
    value: 'X-API-Key',
    hint: '或 Bearer kb_…',
    tone: 'sky',
    icon: KeyRound,
  },
])

const createOpen = ref(false)
const creating = ref(false)
const createError = ref('')
const createdKey = ref<ApiKeyCreated | null>(null)

const pendingRevoke = ref<ApiKeyRead | null>(null)
const confirmOpen = ref(false)
const revoking = ref(false)
const actionError = ref('')
const notice = ref('')

const revokeDescription = computed(() =>
  pendingRevoke.value
    ? `将吊销「${pendingRevoke.value.name}」（前缀 ${pendingRevoke.value.key_prefix}）。吊销后使用该 Key 的 MCP Server / 脚本会立即收到 401，且无法恢复。`
    : '',
)

watch(createOpen, (value) => {
  if (!value) {
    createdKey.value = null
  }
})

onMounted(() => {
  void load()
})

function openCreate() {
  createError.value = ''
  createdKey.value = null
  createOpen.value = true
}

async function submitCreate(name: string) {
  creating.value = true
  createError.value = ''
  notice.value = ''
  try {
    createdKey.value = await create(name)
  } catch (err) {
    createError.value = apiErrorMessage(err)
  } finally {
    creating.value = false
  }
}

function askRevoke(key: ApiKeyRead) {
  pendingRevoke.value = key
  confirmOpen.value = true
}

async function confirmRevoke() {
  const target = pendingRevoke.value
  if (!target) {
    return
  }
  revoking.value = true
  actionError.value = ''
  notice.value = ''
  try {
    await revoke(target.id)
    notice.value = `已吊销 API Key「${target.name}」，使用它的请求现在会立即返回 401。`
  } catch (err) {
    actionError.value = `吊销失败：${apiErrorMessage(err)}`
  } finally {
    revoking.value = false
    confirmOpen.value = false
    pendingRevoke.value = null
  }
}
</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-4">
    <PageHeader
      title="API Key"
      eyebrow="Machine Access"
      description="用于 MCP Server、CLI 与外部脚本访问知识库。服务端只存 SHA-256 摘要，完整 Key 仅在创建时展示一次。"
      :icon="KeyRound"
    >
      <template #actions>
        <SystemStatus />
      </template>
    </PageHeader>

    <StatStrip :items="keyStats" class="shrink-0" />

    <p
      v-if="error || actionError"
      class="border-destructive/30 bg-destructive/5 text-destructive shrink-0 rounded-lg border px-3 py-2 text-sm"
      role="alert"
    >
      {{ actionError || error }}
    </p>
    <p
      v-if="notice"
      class="flex shrink-0 items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
      role="status"
    >
      <span>{{ notice }}</span>
      <button
        type="button"
        class="cursor-pointer text-xs opacity-70 transition-opacity hover:opacity-100"
        aria-label="关闭提示"
        @click="notice = ''"
      >
        关闭
      </button>
    </p>

    <Card class="flex min-h-0 flex-1 flex-col overflow-hidden p-0">
      <div class="flex shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2.5">
        <span class="text-sm font-medium">凭据列表</span>
        <span
          class="bg-muted text-muted-foreground rounded-full px-2 py-0.5 text-[11px]"
          data-testid="api-key-count"
        >
          {{ keys.length }} 个有效
        </span>
        <div class="ml-auto flex items-center gap-2">
          <Button size="sm" variant="outline" :disabled="loading" @click="load">
            <RefreshCw :class="['size-3.5', loading && 'animate-spin']" />
            刷新
          </Button>
          <Button size="sm" @click="openCreate">
            <Plus class="size-3.5" />
            创建 API Key
          </Button>
        </div>
      </div>

      <div class="scrollbar-thin min-h-0 flex-1 overflow-auto">
        <table class="w-full text-sm">
          <thead
            class="bg-table-head text-muted-foreground sticky top-0 z-10 [&_th]:text-[12px] [&_th]:font-medium"
          >
            <tr>
              <th class="border-b px-4 py-2.5 text-left">名称</th>
              <th class="border-b px-4 py-2.5 text-left">Key 前缀</th>
              <th class="border-b px-4 py-2.5 text-left">创建时间</th>
              <th class="border-b px-4 py-2.5 text-left">最后使用时间</th>
              <th class="border-b px-4 py-2.5 text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="key in keys"
              :key="key.id"
              class="hover:bg-primary/[0.035] border-b transition-colors"
            >
              <td class="px-4 py-3">
                <div class="flex items-center gap-2.5">
                  <span
                    class="bg-primary/8 text-primary flex size-8 shrink-0 items-center justify-center rounded-lg"
                    aria-hidden="true"
                  >
                    <KeyRound class="size-4" />
                  </span>
                  <span class="font-medium">{{ key.name }}</span>
                </div>
              </td>
              <td class="px-4 py-3">
                <code
                  class="bg-muted text-muted-foreground rounded-md border px-2 py-1 font-mono text-xs"
                  >{{ key.key_prefix }}••••••••••••</code
                >
              </td>
              <td class="text-muted-foreground tnum px-4 py-3 text-xs">
                {{ formatDateTime(key.created_at) }}
              </td>
              <td class="tnum px-4 py-3 text-xs">
                <span
                  v-if="key.last_used_at"
                  class="inline-flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400"
                >
                  <span class="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
                  {{ formatDateTime(key.last_used_at) }}
                </span>
                <span v-else class="text-muted-foreground">从未使用</span>
              </td>
              <td class="px-4 py-3 text-right">
                <button
                  type="button"
                  class="text-muted-foreground hover:bg-destructive/8 hover:text-destructive inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs transition-colors"
                  @click="askRevoke(key)"
                >
                  <Trash2 class="size-3.5" />
                  吊销
                </button>
              </td>
            </tr>
            <tr v-if="!loading && keys.length === 0">
              <td colspan="5" class="px-4 py-14 text-center">
                <div class="mx-auto flex max-w-xs flex-col items-center gap-2">
                  <span
                    class="bg-primary/8 text-primary flex size-12 items-center justify-center rounded-2xl"
                    aria-hidden="true"
                  >
                    <KeyRound class="size-5" />
                  </span>
                  <p class="text-foreground text-sm font-medium">还没有 API Key</p>
                  <p class="text-muted-foreground text-xs leading-relaxed">
                    创建第一个 Key，用于挂载 MCP Server、CLI 同步或调用 HTTP API。
                  </p>
                  <Button size="sm" class="mt-1" @click="openCreate">
                    <Plus class="size-3.5" />
                    创建 API Key
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="loading && keys.length === 0">
              <td colspan="5" class="text-muted-foreground px-4 py-14 text-center text-sm">
                加载中…
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </Card>

    <ApiKeyCreateDialog
      v-model:open="createOpen"
      :pending="creating"
      :error="createError"
      :created="createdKey"
      @submit="submitCreate"
    />
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="确认吊销 API Key"
      :description="revokeDescription"
      confirm-text="吊销"
      :pending="revoking"
      @confirm="confirmRevoke"
    />
  </div>
</template>
