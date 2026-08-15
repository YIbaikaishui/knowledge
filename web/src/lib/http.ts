import axios from 'axios'
import { clearAccessToken, getAccessToken } from '@/lib/auth-token'

const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '/api',
  timeout: 10000,
})

http.interceptors.request.use((config) => {
  const token = getAccessToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      const url = error.config?.url ?? ''
      const isLoginOrRegister =
        url.includes('/auth/login') || url.includes('/auth/register')
      if (!isLoginOrRegister) {
        clearAccessToken()
        const path = window.location.pathname
        if (path !== '/login') {
          window.location.assign('/login')
        }
      }
    }
    return Promise.reject(error)
  },
)

export default http
