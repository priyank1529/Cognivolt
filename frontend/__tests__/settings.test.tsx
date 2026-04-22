import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import AccountSettingsPage from '@/app/(authenticated)/settings/account/page'

// ─── Mock Next.js router ─────────────────────────────────────────
const mockPush = vi.fn()
const mockReplace = vi.fn()
const mockRefresh = vi.fn()

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: mockPush,
    replace: mockReplace,
    refresh: mockRefresh,
  }),
}))

// ─── Mock useAuth ───────────────────────────────────────────────
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    session: { user: { id: 'test-user-id', email: 'test@example.com' } },
    isLoading: false,
    isOnboarded: true,
  }),
}))

// ─── Mock Supabase ───────────────────────────────────────────────
const mockSignOut = vi.fn().mockResolvedValue({ error: null })

vi.mock('@/lib/supabase/client', () => ({
  getBrowserClient: () => ({
    auth: {
      signOut: mockSignOut,
    },
  }),
}))

// ─── Mock API client ─────────────────────────────────────────────
const mockGetMe = vi.fn()
const mockGetProviders = vi.fn()
const mockDeleteMe = vi.fn()
const mockUploadAvatar = vi.fn()

vi.mock('@/lib/api/client', () => ({
  usersApi: {
    getMe: (...args: unknown[]) => mockGetMe(...args),
    deleteMe: (...args: unknown[]) => mockDeleteMe(...args),
    getProviders: (...args: unknown[]) => mockGetProviders(...args),
  },
  avatarApi: {
    uploadAvatar: (...args: unknown[]) => mockUploadAvatar(...args),
  },
}))

// ─── Shared setup ─────────────────────────────────────────────────
let user: ReturnType<typeof userEvent.setup>

beforeEach(() => {
  user = userEvent.setup()
  vi.clearAllMocks()
  mockGetMe.mockResolvedValue({
    data: { data: { email: 'test@example.com', display_name: 'Test User' } },
    error: null,
  })
  mockGetProviders.mockResolvedValue({
    data: { data: { providers: ['google', 'email'] } },
    error: null,
  })
  mockDeleteMe.mockResolvedValue({ data: {}, error: null })
  mockUploadAvatar.mockResolvedValue({ data: { avatar_url: 'https://example.com/avatar.jpg' }, error: null })
})

// ─── AccountSettingsPage Tests ─────────────────────────────────

describe('AccountSettingsPage', () => {
  it('renders user email from GET /users/me', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => {
      expect(screen.getByText('test@example.com')).toBeInTheDocument()
    })
  })

  it('renders connected providers from GET /users/me/providers', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => {
      expect(screen.getByText('google')).toBeInTheDocument()
      expect(screen.getByText('email')).toBeInTheDocument()
    })
  })

  it('shows "File must be under 5MB" for files larger than 5MB', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => screen.getByText('test@example.com'))
    const fileInput = screen.getByLabelText(/upload avatar/i)
    const largeFile = new File(['x'.repeat(6 * 1024 * 1024)], 'large.png', { type: 'image/png' })
    await user.upload(fileInput, largeFile)
    await waitFor(() => {
      expect(screen.getByText(/file must be under 5mb/i)).toBeInTheDocument()
    })
    expect(mockUploadAvatar).not.toHaveBeenCalled()
  })

  it('calls uploadAvatar with valid file', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => screen.getByText('test@example.com'))
    const fileInput = screen.getByLabelText(/upload avatar/i)
    const smallFile = new File(['x'], 'avatar.png', { type: 'image/png' })
    await user.upload(fileInput, smallFile)
    await waitFor(() => {
      expect(mockUploadAvatar).toHaveBeenCalled()
    })
  })
})

describe('AccountSettingsPage — deletion', () => {
  it('shows delete confirmation modal when delete button is clicked', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => screen.getByText('test@example.com'))
    await user.click(screen.getByRole('button', { name: /delete account/i }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('delete button is disabled until "delete" is typed', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => screen.getByText('test@example.com'))
    await user.click(screen.getByRole('button', { name: /delete account/i }))
    // Confirm button should be disabled initially
    const confirmBtn = screen.getByRole('button', { name: /confirm/i })
    expect(confirmBtn).toBeDisabled()
    // Type "delete"
    await user.type(screen.getByLabelText(/type "delete" to confirm/i), 'delete')
    expect(confirmBtn).toBeEnabled()
  })

  it('on confirm: calls DELETE /users/me, signOut, and redirects to /login', async () => {
    render(<AccountSettingsPage />)
    await waitFor(() => screen.getByText('test@example.com'))
    await user.click(screen.getByRole('button', { name: /delete account/i }))
    await user.type(screen.getByLabelText(/type "delete" to confirm/i), 'delete')
    await user.click(screen.getByRole('button', { name: /confirm/i }))
    await waitFor(() => {
      expect(mockDeleteMe).toHaveBeenCalled()
    })
    await waitFor(() => {
      expect(mockSignOut).toHaveBeenCalled()
    })
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith('/login')
    })
  })
})
