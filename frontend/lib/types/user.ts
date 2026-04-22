export interface UserProfile {
  user_id: string
  email: string
  display_name: string | null
  avatar_url: string | null
  onboarded: boolean
  plan: string
  interests: string[]
  created_at: string
}

export interface UpdateUserPayload {
  display_name?: string
  timezone?: string
  preferred_model?: string
  avatar_url?: string
  interests?: string[]
  onboarded?: boolean
}
