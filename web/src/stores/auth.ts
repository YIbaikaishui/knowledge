import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import { clearAccessToken, getAccessToken, setAccessToken } from '@/lib/auth-token'
import type { LoginPayload, RegisterPayload, UserRead } from '@/types/auth'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(getAccessToken())
  const user = ref<UserRead | null>(null)

  const isAuthenticated = computed(() => Boolean(token.value))
  const displayName = computed(() => user.value?.email ?? '未登录')

  async function login(payload: LoginPayload) {
    const { data } = await authApi.login(payload)
    token.value = data.access_token
    setAccessToken(data.access_token)
    await loadMe()
  }

  async function register(payload: RegisterPayload) {
    await authApi.register(payload)
    await login(payload)
  }

  async function loadMe() {
    if (!token.value) {
      user.value = null
      return
    }
    const { data } = await authApi.fetchMe()
    user.value = data
  }

  function logout() {
    token.value = ''
    user.value = null
    clearAccessToken()
  }

  return { token, user, isAuthenticated, displayName, login, register, loadMe, logout }
})
