export interface RouteContext {
  isAuthenticated: boolean
  isOnboarded: boolean
  path: string
  nextParam?: string
}

export type RouteDecision =
  | { action: 'redirect'; url: string }
  | { action: 'pass' }

export function decideRoute(ctx: RouteContext): RouteDecision {
  const { isAuthenticated, isOnboarded, path, nextParam } = ctx

  // 1. Auth routes — always pass through (prevents redirect loops)
  const authRoutes = ['/login', '/signup', '/auth/', '/forgot-password', '/reset-password']
  if (authRoutes.some(route => path.startsWith(route))) {
    return { action: 'pass' }
  }

  // 2. Unauthenticated — redirect to /login
  if (!isAuthenticated) {
    const url = nextParam ? `/login?next=${encodeURIComponent(nextParam)}` : '/login'
    return { action: 'redirect', url }
  }

  // 3. Authenticated + NOT onboarded
  if (!isOnboarded) {
    // Allow access to onboarding routes
    if (path.startsWith('/onboarding')) {
      return { action: 'pass' }
    }
    // Redirect to first onboarding step
    return { action: 'redirect', url: '/onboarding/profile' }
  }

  // 4. Authenticated + onboarded — allow access
  if (isAuthenticated && isOnboarded) {
    // Redirect /login → /dashboard
    if (path === '/login' || path === '/') {
      return { action: 'redirect', url: '/dashboard' }
    }
    // Redirect /onboarding/* → /dashboard
    if (path.startsWith('/onboarding')) {
      return { action: 'redirect', url: '/dashboard' }
    }
  }

  return { action: 'pass' }
}
