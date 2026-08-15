import { storeToRefs } from 'pinia'
import { useAuthStore } from '@/stores/auth'

export function useAuth() {
  const store = useAuthStore()
  const { user, isAuthenticated, displayName } = storeToRefs(store)
  return {
    user,
    isAuthenticated,
    displayName,
    login: store.login,
    register: store.register,
    loadMe: store.loadMe,
    logout: store.logout,
  }
}
