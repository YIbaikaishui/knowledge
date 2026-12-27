<script setup lang="ts">
import {
  ArrowRight,
  BookOpen,
  Database,
  Eye,
  EyeOff,
  Loader2,
  LockKeyhole,
  Mail,
  Plug,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import { ref, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/composables/useAuth'
import { apiErrorMessage } from '@/lib/api-error'
import { APP_MARK, APP_NAME } from '@/config/brand'

const { login, register } = useAuth()
const router = useRouter()
const route = useRoute()

const mode = ref<'login' | 'register'>('login')
const email = ref('')
const password = ref('')
const pending = ref(false)
const error = ref('')
const showPassword = ref(false)

const redirect = computedRedirect()

const features: { icon: Component; title: string; description: string }[] = [
  {
    icon: Sparkles,
    title: '混合检索 · RRF 融合',
    description: 'pgvector 语义 + PostgreSQL 关键词双路召回，RRF 融合名次，每条命中可解释。',
  },
  {
    icon: Plug,
    title: 'MCP 7 工具接入',
    description: 'Claude Code / Codex 通过标准 MCP 挂载，知识库与 Chat Memory 即插即用。',
  },
  {
    icon: ShieldCheck,
    title: '私有化部署',
    description: '数据留在你自己的 PostgreSQL，API Key 仅存摘要，可选本地 LLM 全链路闭环。',
  },
]

function computedRedirect() {
  const raw = route.query.redirect
  return typeof raw === 'string' && raw.startsWith('/') ? raw : '/wiki'
}

function switchMode(next: 'login' | 'register') {
  mode.value = next
  error.value = ''
}

async function submit() {
  pending.value = true
  error.value = ''
  try {
    if (mode.value === 'register') {
      await register({ email: email.value, password: password.value })
    } else {
      await login({ email: email.value, password: password.value })
    }
    await router.replace(redirect)
  } catch (err) {
    error.value = apiErrorMessage(err)
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="bg-page flex min-h-svh">
    <!-- Brand / marketing panel -->
    <aside
      class="bg-sidebar text-sidebar-foreground relative hidden w-[46%] flex-col justify-between overflow-hidden p-12 lg:flex xl:w-[48%]"
    >
      <div class="brand-glow pointer-events-none absolute inset-0" aria-hidden="true" />
      <div class="hero-grid pointer-events-none absolute inset-0 opacity-60" aria-hidden="true" />

      <div class="relative flex items-center gap-3">
        <span
          class="from-sidebar-primary to-[#6a7cff] text-sidebar-primary-foreground flex size-10 items-center justify-center rounded-xl bg-gradient-to-br text-sm font-bold shadow-[0_8px_24px_-8px_rgba(127,155,255,0.9)]"
          aria-hidden="true"
        >
          {{ APP_MARK }}
        </span>
        <div class="leading-tight">
          <p class="text-base font-semibold text-white">{{ APP_NAME }}</p>
          <p class="text-[11px] tracking-[0.14em] text-white/40 uppercase">
            Enterprise Knowledge Console
          </p>
        </div>
      </div>

      <div class="relative max-w-md">
        <span
          class="inline-flex items-center gap-1.5 rounded-full border border-white/12 bg-white/6 px-3 py-1 text-[11px] text-white/70"
        >
          <Database class="size-3.5 text-sidebar-primary" />
          检索增强生成 · 企业级知识底座
        </span>
        <h1 class="mt-5 text-[30px] leading-[1.2] font-semibold tracking-tight text-white">
          把企业知识沉淀成<br />
          <span class="text-sidebar-primary">可检索、可问答、可接入</span> 的资产
        </h1>
        <p class="mt-3 text-sm leading-relaxed text-white/55">
          一套私有化 RAG 工作台：从文档导入、切块向量化，到混合检索、AI 引用问答与跨会话记忆，
          全部跑在你自己的基础设施上。
        </p>

        <ul class="mt-8 flex flex-col gap-3">
          <li
            v-for="feature in features"
            :key="feature.title"
            class="flex items-start gap-3 rounded-xl border border-white/8 bg-white/[0.04] p-3.5 backdrop-blur-sm"
          >
            <span
              class="text-sidebar-primary mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/8"
              aria-hidden="true"
            >
              <component :is="feature.icon" class="size-4" />
            </span>
            <div class="min-w-0">
              <p class="text-sm font-medium text-white">{{ feature.title }}</p>
              <p class="mt-0.5 text-xs leading-relaxed text-white/45">
                {{ feature.description }}
              </p>
            </div>
          </li>
        </ul>
      </div>

      <div class="relative flex items-center gap-5 text-[11px] text-white/35">
        <span class="inline-flex items-center gap-1.5">
          <BookOpen class="size-3.5" />
          Library · Document · Chunk · Query
        </span>
        <span class="h-3 w-px bg-white/15" aria-hidden="true" />
        <span>M1–M4 已交付</span>
      </div>
    </aside>

    <!-- Auth form -->
    <main class="flex flex-1 items-center justify-center px-5 py-10">
      <div class="w-full max-w-[400px]">
        <!-- Compact brand for narrow screens -->
        <div class="mb-8 flex items-center gap-3 lg:hidden">
          <span
            class="bg-primary text-primary-foreground flex size-10 items-center justify-center rounded-xl text-sm font-bold"
            aria-hidden="true"
          >
            {{ APP_MARK }}
          </span>
          <div class="leading-tight">
            <p class="text-base font-semibold">{{ APP_NAME }}</p>
            <p class="text-muted-foreground text-[11px]">混合检索 · 私有化部署 · MCP 接入</p>
          </div>
        </div>

        <div class="mb-6">
          <h2 class="text-[22px] font-semibold tracking-tight">
            {{ mode === 'login' ? '欢迎回来' : '创建账号' }}
          </h2>
          <p class="text-muted-foreground mt-1 text-sm">
            {{
              mode === 'login'
                ? '登录你的知识库控制台，继续检索与沉淀。'
                : '注册后即可拥有独立的知识库与记忆空间。'
            }}
          </p>
        </div>

        <div class="bg-muted mb-5 grid grid-cols-2 gap-1 rounded-lg p-1" role="tablist">
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'login'"
            :class="[
              'cursor-pointer rounded-md py-1.5 text-sm font-medium transition-colors',
              mode === 'login'
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            ]"
            @click="switchMode('login')"
          >
            登录
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'register'"
            :class="[
              'cursor-pointer rounded-md py-1.5 text-sm font-medium transition-colors',
              mode === 'register'
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            ]"
            @click="switchMode('register')"
          >
            注册
          </button>
        </div>

        <form class="flex flex-col gap-4" @submit.prevent="submit">
          <div class="flex flex-col gap-1.5">
            <Label for="email">邮箱</Label>
            <div class="relative">
              <Mail
                class="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
                aria-hidden="true"
              />
              <Input
                id="email"
                v-model="email"
                type="email"
                required
                autocomplete="username"
                spellcheck="false"
                class="h-10 pl-9"
                placeholder="you@company.com…"
              />
            </div>
          </div>
          <div class="flex flex-col gap-1.5">
            <Label for="password">密码</Label>
            <div class="relative">
              <LockKeyhole
                class="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
                aria-hidden="true"
              />
              <Input
                id="password"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                required
                minlength="8"
                :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                class="h-10 pr-10 pl-9"
                placeholder="至少 8 位…"
              />
              <button
                type="button"
                class="text-muted-foreground hover:text-foreground absolute top-1/2 right-2 flex size-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-md transition-colors"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                :aria-pressed="showPassword"
                @click="showPassword = !showPassword"
              >
                <EyeOff v-if="showPassword" class="size-4" />
                <Eye v-else class="size-4" />
              </button>
            </div>
            <p v-if="mode === 'register'" class="text-muted-foreground text-xs">
              密码至少 8 位，仅用于本地账号登录。
            </p>
          </div>

          <p
            v-if="error"
            class="border-destructive/30 bg-destructive/5 text-destructive rounded-lg border px-3 py-2 text-sm"
            role="alert"
          >
            {{ error }}
          </p>

          <Button type="submit" class="h-10 w-full" :disabled="pending">
            <Loader2 v-if="pending" class="size-4 animate-spin" aria-hidden="true" />
            <template v-if="pending">提交中…</template>
            <template v-else>
              {{ mode === 'login' ? '登录控制台' : '注册并登录' }}
              <ArrowRight class="size-4" />
            </template>
          </Button>
        </form>

        <button
          type="button"
          class="text-muted-foreground hover:text-foreground mx-auto mt-5 block cursor-pointer text-sm underline-offset-4 hover:underline"
          @click="switchMode(mode === 'login' ? 'register' : 'login')"
        >
          {{ mode === 'login' ? '还没有账号？立即注册' : '已有账号？返回登录' }}
        </button>

        <p class="text-muted-foreground mt-8 text-center text-[11px]">
          {{ APP_NAME }} · 数据与向量均存储在本地 PostgreSQL
        </p>
      </div>
    </main>
  </div>
</template>
