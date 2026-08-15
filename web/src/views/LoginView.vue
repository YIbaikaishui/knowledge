<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/composables/useAuth'
import { apiErrorMessage } from '@/lib/api-error'

const { login, register } = useAuth()
const router = useRouter()
const route = useRoute()

const mode = ref<'login' | 'register'>('login')
const email = ref('')
const password = ref('')
const pending = ref(false)
const error = ref('')

const redirect = computedRedirect()

function computedRedirect() {
  const raw = route.query.redirect
  return typeof raw === 'string' && raw.startsWith('/') ? raw : '/wiki'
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
  <div class="bg-muted/40 flex min-h-svh items-center justify-center p-4">
    <Card class="w-full max-w-sm">
      <CardHeader>
        <CardTitle>{{ mode === 'login' ? '登录 Knowledge Admin' : '注册账号' }}</CardTitle>
      </CardHeader>
      <CardContent>
        <form class="flex flex-col gap-4" @submit.prevent="submit">
          <div class="flex flex-col gap-1.5">
            <Label for="email">邮箱</Label>
            <Input id="email" v-model="email" type="email" required autocomplete="username" />
          </div>
          <div class="flex flex-col gap-1.5">
            <Label for="password">密码</Label>
            <Input
              id="password"
              v-model="password"
              type="password"
              required
              minlength="8"
              autocomplete="current-password"
            />
          </div>
          <p v-if="error" class="text-destructive text-sm" role="alert">{{ error }}</p>
          <Button type="submit" :disabled="pending">
            {{ pending ? '提交中…' : mode === 'login' ? '登录' : '注册并登录' }}
          </Button>
          <button
            type="button"
            class="text-muted-foreground hover:text-foreground cursor-pointer text-sm underline-offset-4 hover:underline"
            @click="mode = mode === 'login' ? 'register' : 'login'"
          >
            {{ mode === 'login' ? '没有账号？去注册' : '已有账号？去登录' }}
          </button>
        </form>
      </CardContent>
    </Card>
  </div>
</template>
