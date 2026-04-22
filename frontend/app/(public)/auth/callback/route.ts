import { NextRequest, NextResponse } from 'next/server'
import { createServerClient } from '@supabase/ssr'

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get('code')
  const proto = request.headers.get('x-forwarded-proto') ?? 'https'
  const host = request.headers.get('host') ?? request.nextUrl.host
  const origin = `${proto}://${host}`

  if (!code) {
    return NextResponse.redirect(new URL('/login?error=no_code', origin))
  }

  const response = NextResponse.next()

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll()
        },
        setAll(cookiesToSet) {
          cookiesToSet.forEach(({ name, value }) => {
            response.cookies.set(name, value)
          })
        },
      },
    }
  )

  const { data: { session }, error } = await supabase.auth.exchangeCodeForSession(code)

  if (error || !session) {
    return NextResponse.redirect(new URL('/login?error=auth_callback_failed', origin))
  }

  const isOnboarded = session.user.user_metadata?.onboarded === true
  const redirectUrl = isOnboarded ? '/dashboard' : '/onboarding/profile'

  // Copy session cookies from the intermediate response to the redirect response,
  // otherwise the browser never receives them and getUser() returns null on the next request.
  const redirectResponse = NextResponse.redirect(new URL(redirectUrl, origin))
  response.cookies.getAll().forEach((cookie) => {
    redirectResponse.cookies.set(cookie.name, cookie.value)
  })
  return redirectResponse
}
