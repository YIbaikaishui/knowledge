export type UserRead = {
  id: number
  email: string
  is_active: boolean
  created_at: string
}

export type Token = {
  access_token: string
  token_type: string
}

export type LoginPayload = {
  email: string
  password: string
}

export type RegisterPayload = {
  email: string
  password: string
}
