import http from '@/lib/http'
import type { HealthRead } from '@/types/wiki'

export function fetchHealth() {
  return http.get<HealthRead>('/health')
}
