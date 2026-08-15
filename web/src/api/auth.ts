import http from '@/lib/http'
import type { LoginPayload, RegisterPayload, Token, UserRead } from '@/types/auth'

export function login(payload: LoginPayload) {
  return http.post<Token>('/auth/login', payload)
}

export function register(payload: RegisterPayload) {
  return http.post<UserRead>('/auth/register', payload)
}

export function fetchMe() {
  return http.get<UserRead>('/auth/me')
}
