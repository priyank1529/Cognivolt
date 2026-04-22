import { type NextRequest, NextResponse } from 'next/server'
import { updateSession } from '@/lib/supabase/middleware'
import { decideRoute, type RouteContext } from '@/lib/middleware/routing'

export async function middleware(request: NextRequest) {
  const { response: supabaseResponse, user } = await updateSession(request)

  // If updateSession already issued a redirect (unauthenticated on protected route),
  // honour it immediately without running routing logic.
  if (supabaseResponse.status >= 300 && supabaseResponse.status < 400) {
    return supabaseResponse
  }

  const isAuthenticated = !!user
  const isOnboarded = user?.user_metadata?.onboarded === true

  const path = request.nextUrl.pathname
  const nextParam = request.nextUrl.searchParams.get('next') ?? undefined

  const ctx: RouteContext = { isAuthenticated, isOnboarded, path, nextParam }
  const decision = decideRoute(ctx)

  if (decision.action === 'redirect') {
    return NextResponse.redirect(new URL(decision.url, request.url))
  }

  return supabaseResponse
}

export const config = {
  matcher: [
    /*
     * Match all request paths except:
     * - _next/static (static files)
     * - _next/image (image optimization)
     * - favicon.ico (favicon)
     * - public folder
     */
    '/((?!_next/static|_next/image|favicon.ico|.*\\..*$).*)',
  ],
}
