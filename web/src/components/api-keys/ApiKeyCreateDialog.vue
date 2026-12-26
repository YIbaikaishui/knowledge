<script setup lang="ts">
import { Check, Copy, KeyRound, ShieldAlert } from '@lucide/vue'
import { ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { ApiKeyCreated } from '@/types/api-key'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    pending?: boolean
    error?: string
    /** Set after a successful create; switches the dialog to the one-time reveal step. */
    created?: ApiKeyCreated | null
  }>(),
  {
    pending: false,
    error: '',
    created: null,
  },
)

const emit = defineEmits<{
  submit: [name: string]
}>()

const name = ref('')
const copied = ref(false)
const copyError = ref('')

watch(
  () => open.value,
  (value) => {
    if (value) {
      name.value = ''
      copied.value = false
      copyError.value = ''
    }
  },
)

watch(
  () => props.created,
  () => {
    copied.value = false
    copyError.value = ''
  },
)

function submit() {
  const trimmed = name.value.trim()
  if (!trimmed || props.pending) {
    return
  }
  emit('submit', trimmed)
}

async function copyKey() {
  if (!props.created) {
    return
  }
  copyError.value = ''
  try {
    await navigator.clipboard.writeText(props.created.key)
    copied.value = true
  } catch {
    copied.value = false
    copyError.value = '复制失败，请手动选中上面的 Key 复制。'
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-w-lg">
      <template v-if="created">
        <DialogHeader>
          <DialogTitle class="flex items-center gap-2">
            <KeyRound class="text-primary size-4" />
            API Key 已创建
          </DialogTitle>
          <DialogDescription>
            请立即保存。完整 Key <strong>仅展示一次</strong>，关闭弹窗后无法再次查看。
          </DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-3">
          <p
            class="flex items-start gap-2 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
            role="status"
            data-testid="api-key-once-notice"
          >
            <ShieldAlert class="mt-0.5 size-3.5 shrink-0" />
            <span>
              仅展示一次：服务端只保存 SHA-256 摘要，之后列表里只会显示前缀
              <code class="font-mono">{{ created.key_prefix }}</code
              >。
            </span>
          </p>
          <div class="flex items-center gap-2">
            <code
              class="bg-muted min-w-0 flex-1 rounded-md px-3 py-2 font-mono text-xs break-all select-all"
              data-testid="created-api-key"
              >{{ created.key }}</code
            >
            <Button type="button" variant="outline" class="shrink-0" @click="copyKey">
              <Check v-if="copied" class="size-3.5" />
              <Copy v-else class="size-3.5" />
              {{ copied ? '已复制' : '复制' }}
            </Button>
          </div>
          <p v-if="copyError" class="text-destructive text-xs" role="alert">{{ copyError }}</p>
          <p class="text-muted-foreground text-xs leading-relaxed">
            在 Claude Code / Codex 的 MCP 配置中把它设为
            <code class="font-mono">KNOWLEDGE_API_KEY</code>；脚本里可放在
            <code class="font-mono">X-API-Key</code> 或
            <code class="font-mono">Authorization: Bearer</code> 请求头。
          </p>
        </div>
        <DialogFooter>
          <Button type="button" @click="open = false">我已保存，关闭</Button>
        </DialogFooter>
      </template>
      <form v-else class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>创建 API Key</DialogTitle>
          <DialogDescription>
            给 Key 起一个用途名（例如「Claude Code」），创建后会显示一次完整 Key。
          </DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-1.5">
          <Label for="api-key-name">用途名称</Label>
          <Input
            id="api-key-name"
            v-model="name"
            required
            maxlength="100"
            :disabled="pending"
            placeholder="例如：Claude Code"
            autocomplete="off"
          />
        </div>
        <p
          v-if="error"
          class="border-destructive/30 bg-destructive/5 text-destructive rounded-md border px-3 py-2 text-xs"
          role="alert"
        >
          {{ error }}
        </p>
        <DialogFooter>
          <Button type="button" variant="outline" :disabled="pending" @click="open = false">
            取消
          </Button>
          <Button type="submit" :disabled="pending || !name.trim()">
            {{ pending ? '创建中…' : '创建' }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
