import { createBrowserClient } from '@supabase/ssr'

export function createBrowserClientSingleton() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
  )
}

let browserClient: ReturnType<typeof createBrowserClientSingleton> | undefined

export function getBrowserClient() {
  if (!browserClient) {
    browserClient = createBrowserClientSingleton()
  }
  return browserClient
}
