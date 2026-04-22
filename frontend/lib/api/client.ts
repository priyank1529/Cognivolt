import axios, { AxiosHeaders } from 'axios'
import type { AxiosInstance, InternalAxiosRequestConfig } from 'axios'
import type { AdminCheckResponse, AdminUsersResponse } from '@/lib/types/admin'
import type {
  ContentFilters,
  ContentItem,
  ContentListResponse,
  CreateContentPayload,
  UpdateContentPayload,
} from '@/lib/types/content'
import type { UpdateUserPayload, UserProfile } from '@/lib/types/user'

// Extend the Axios request config to carry the _retry flag for 401 handling
interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

const apiClient: AxiosInstance = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
})

// Attach Bearer token from Supabase session on every request
apiClient.interceptors.request.use(async (config) => {
  const { getBrowserClient } = await import('@/lib/supabase/client')
  const supabase = getBrowserClient()
  const { data: { session } } = await supabase.auth.getSession()
  if (session?.access_token) {
    config.headers = AxiosHeaders.from(config.headers)
    config.headers.set('Authorization', `Bearer ${session.access_token}`)
  }
  return config
})

// Refresh session on 401 and retry once, then redirect to /login
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config as RetryableRequestConfig | undefined

    if (!originalRequest) {
      return Promise.reject(error)
    }

    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true

      try {
        // Attempt session refresh via Supabase
        const { getBrowserClient } = await import('@/lib/supabase/client')
        const supabase = getBrowserClient()
        const { data: { session }, error: refreshError } =
          await supabase.auth.refreshSession()

        if (refreshError || !session) {
          window.location.href = '/login'
          return Promise.reject(error)
        }

        // Retry original request with new token
        originalRequest.headers = AxiosHeaders.from(originalRequest.headers)
        originalRequest.headers.set('Authorization', `Bearer ${session.access_token}`)
        return apiClient(originalRequest)
      } catch {
        window.location.href = '/login'
        return Promise.reject(error)
      }
    }

    return Promise.reject(error)
  }
)

export default apiClient

// ─── API methods ───────────────────────────────────────────────

export const usersApi = {
  getMe: () => apiClient.get<{ data: UserProfile }>('/api/v1/users/me'),

  createMe: () => apiClient.post<{ data: UserProfile }>('/api/v1/users/me'),

  updateMe: (data: UpdateUserPayload) =>
    apiClient.patch<{ data: UserProfile }>('/api/v1/users/me', data),

  deleteMe: () => apiClient.delete('/api/v1/users/me'),

  getProviders: () => apiClient.get('/api/v1/users/me/providers'),
}

export const onboardingApi = {
  submitStep: (step: string, data: Record<string, unknown>) =>
    apiClient.post('/api/v1/users/me/onboarding', { step, data }),
}

export const avatarApi = {
  uploadAvatar: (formData: FormData) =>
    apiClient.post('/api/v1/users/me/avatar', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
}

export const authApi = {
  verify: () => apiClient.get('/api/v1/auth/verify'),
}

export const contentApi = {
  list: (filters?: ContentFilters) =>
    apiClient.get<ContentListResponse>('/api/v1/content', { params: filters }),

  create: (payload: CreateContentPayload) =>
    apiClient.post<{ data: ContentItem; message: string }>('/api/v1/content', payload),

  upload: (file: File, userNote?: string) => {
    const form = new FormData()
    form.append('file', file)
    if (userNote) form.append('user_note', userNote)
    return apiClient.post<{ data: ContentItem; message: string }>('/api/v1/content/upload', form)
  },

  get: (id: string) =>
    apiClient.get<{ data: ContentItem }>(`/api/v1/content/${id}`),

  update: (id: string, payload: UpdateContentPayload) =>
    apiClient.patch<{ data: ContentItem }>(`/api/v1/content/${id}`, payload),

  delete: (id: string) =>
    apiClient.delete<{ message: string }>(`/api/v1/content/${id}`),

  retry: (id: string) =>
    apiClient.post<{ message: string }>(`/api/v1/content/${id}/retry`),
}

// ── Graph types ───────────────────────────────────────────────────────────────

export interface GraphNodeApiResponse {
  id: string
  user_id: string
  content_item_id: string
  summary: string | null
  entities: Record<string, unknown> | null
  action_type: string | null
  edge_count: number
  created_at: string
}

export interface GraphEdgeApiResponse {
  id: string
  user_id: string
  source_node_id: string
  target_node_id: string
  edge_type: string
  weight: number
  shared_entity: string | null
  created_at: string
}

export interface GraphNodesListResponse {
  data: GraphNodeApiResponse[]
  total: number
  page: number
  page_size: number
}

export interface GraphEdgesListResponse {
  data: GraphEdgeApiResponse[]
  total: number
  page: number
  page_size: number
}

export const graphApi = {
  listNodes: (params?: { page?: number; page_size?: number; project_id?: string; action_type?: string }) =>
    apiClient.get<GraphNodesListResponse>('/api/v1/graph/nodes', { params }),

  listEdges: (params?: { page?: number; page_size?: number; source_node_id?: string; target_node_id?: string; edge_type?: string }) =>
    apiClient.get<GraphEdgesListResponse>('/api/v1/graph/edges', { params }),

  getNode: (nodeId: string) =>
    apiClient.get<{ data: GraphNodeApiResponse }>(`/api/v1/graph/nodes/${nodeId}`),
}

export const adminApi = {
  check: () =>
    apiClient.get<AdminCheckResponse>('/api/v1/auth/admin-check'),

  listUsers: (page = 1, pageSize = 20) =>
    apiClient.get<AdminUsersResponse>('/api/v1/admin/users', {
      params: { page, page_size: pageSize },
    }),

  suspendUser: (userId: string) =>
    apiClient.post<{ message: string }>(`/api/v1/admin/users/${userId}/suspend`),
}
