import { describe, it, expect } from 'vitest'
import { decideRoute, type RouteContext } from '@/lib/middleware/routing'

describe('decideRoute', () => {
  const makeCtx = (overrides: Partial<RouteContext> = {}): RouteContext => ({
    isAuthenticated: false,
    isOnboarded: false,
    path: '/dashboard',
    nextParam: undefined,
    ...overrides,
  })

  // 1. Unauthenticated request to /dashboard → redirect to /login
  it('redirects unauthenticated /dashboard to /login', () => {
    const ctx = makeCtx({ isAuthenticated: false, path: '/dashboard' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('redirect')
    if (result.action === 'redirect') {
      expect(result.url).toBe('/login')
    }
  })

  // 2. Unauthenticated request with next=/capture → redirect to /login?next=/capture
  it('preserves next param on redirect to login', () => {
    const ctx = makeCtx({ isAuthenticated: false, path: '/dashboard', nextParam: '/capture' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('redirect')
    if (result.action === 'redirect') {
      expect(result.url).toBe('/login?next=%2Fcapture')
    }
  })

  // 3. Authenticated + onboarded request to /login → redirect to /dashboard
  it('redirects onboarded user from /login to /dashboard', () => {
    const ctx = makeCtx({ isAuthenticated: true, isOnboarded: true, path: '/login' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('redirect')
    if (result.action === 'redirect') {
      expect(result.url).toBe('/dashboard')
    }
  })

  // 4. Authenticated + NOT onboarded request to /dashboard → redirect to /onboarding/profile
  it('redirects non-onboarded user from /dashboard to onboarding', () => {
    const ctx = makeCtx({ isAuthenticated: true, isOnboarded: false, path: '/dashboard' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('redirect')
    if (result.action === 'redirect') {
      expect(result.url).toBe('/onboarding/profile')
    }
  })

  // 5. Authenticated + NOT onboarded request to /onboarding/profile → pass through
  it('allows non-onboarded user to access onboarding routes', () => {
    const ctx = makeCtx({ isAuthenticated: true, isOnboarded: false, path: '/onboarding/profile' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('pass')
  })

  // 6. Authenticated + onboarded request to /onboarding/profile → redirect to /dashboard
  it('redirects onboarded user away from onboarding to /dashboard', () => {
    const ctx = makeCtx({ isAuthenticated: true, isOnboarded: true, path: '/onboarding/profile' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('redirect')
    if (result.action === 'redirect') {
      expect(result.url).toBe('/dashboard')
    }
  })

  // 7. Any request to /auth/callback → pass through (no redirect)
  it('passes through /auth/callback without redirect', () => {
    const ctx = makeCtx({ isAuthenticated: false, path: '/auth/callback' })
    const result = decideRoute(ctx)
    expect(result.action).toBe('pass')
  })
})
