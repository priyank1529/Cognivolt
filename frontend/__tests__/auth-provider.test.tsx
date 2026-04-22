import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { AuthProvider, useAuthContext } from '@/components/auth/AuthProvider'
import { render, screen } from '@testing-library/react'
import type { Session, User } from '@supabase/supabase-js'

// Mock the supabase client
vi.mock('@/lib/supabase/client', () => ({
  getBrowserClient: vi.fn(() => ({
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      onAuthStateChange: vi.fn(() => ({
        data: { subscription: { unsubscribe: vi.fn() } },
      })),
    },
  })),
}))

describe('AuthProvider', () => {
  it('throws when useAuthContext is used outside AuthProvider', () => {
    // This would require a separate render without Provider
    expect(() => {
      const { result } = renderHook(() => useAuthContext())
    }).toThrow()
  })

  it('provides correct initial state when no session is provided', () => {
    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <AuthProvider>{children}</AuthProvider>
    )
    const { result } = renderHook(() => useAuthContext(), { wrapper })
    expect(result.current.session).toBe(null)
    expect(result.current.user).toBe(null)
    expect(result.current.isLoading).toBe(true) // starts true, resolves after getSession
    expect(result.current.isOnboarded).toBe(false)
  })

  it('derives isOnboarded=false when user_metadata.onboarded is not true', () => {
    const mockSession: Session = {
      access_token: 'token',
      refresh_token: 'refresh',
      expires_in: 3600,
      expires_at: Date.now() / 1000 + 3600,
      token_type: 'bearer' as const,
      user: {
        id: 'user-1',
        email: 'test@example.com',
        role: 'authenticated',
        aud: 'authenticated',
        app_metadata: {},
        user_metadata: { onboarded: false },
        created_at: new Date().toISOString(),
      } as User,
    }

    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <AuthProvider initialSession={mockSession}>{children}</AuthProvider>
    )
    const { result } = renderHook(() => useAuthContext(), { wrapper })
    expect(result.current.isOnboarded).toBe(false)
  })

  it('derives isOnboarded=true when user_metadata.onboarded is true', () => {
    const mockSession: Session = {
      access_token: 'token',
      refresh_token: 'refresh',
      expires_in: 3600,
      expires_at: Date.now() / 1000 + 3600,
      token_type: 'bearer' as const,
      user: {
        id: 'user-1',
        email: 'test@example.com',
        role: 'authenticated',
        aud: 'authenticated',
        app_metadata: {},
        user_metadata: { onboarded: true },
        created_at: new Date().toISOString(),
      } as User,
    }

    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <AuthProvider initialSession={mockSession}>{children}</AuthProvider>
    )
    const { result } = renderHook(() => useAuthContext(), { wrapper })
    expect(result.current.isOnboarded).toBe(true)
  })
})
