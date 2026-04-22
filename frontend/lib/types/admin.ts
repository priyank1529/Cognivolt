// AdminUser mirrors UserResponse from the backend
export interface AdminUser {
  user_id: string
  email: string
  display_name: string | null
  avatar_url: string | null
  onboarded: boolean
  plan: string
  interests: string[]
  created_at: string
}

export interface AdminUsersResponse {
  data: AdminUser[]
  total: number
  page: number
  page_size: number
}

export interface AdminCheckResponse {
  is_admin: boolean
}
