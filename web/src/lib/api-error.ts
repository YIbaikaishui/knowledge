import axios from 'axios'

export function apiErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (!error.response) {
      return '无法连接后端。请先在一个终端运行 make api，再在另一个终端运行 make web。'
    }
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') {
      return detail
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item: { msg?: string }) => item.msg)
        .filter(Boolean)
        .join('; ')
    }
    if (error.message) {
      return error.message
    }
  }
  return '请求失败'
}
