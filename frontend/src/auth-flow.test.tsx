import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import { Application } from './App'
import { auth } from './auth'
vi.mock('./auth', () => ({
  demoMode: false,
  auth: {
    restore: vi.fn(async () => false),
    login: vi.fn(async () => 'CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED'),
    confirm: vi.fn(async () => 'DONE'),
    logout: vi.fn(async () => {}),
  },
  authMessage: () => 'Sign-in failed.',
}))
it('requires matching compliant new passwords before completing Cognito sign-in', async () => {
  render(
    <RouterProvider
      router={createMemoryRouter([{ path: '*', element: <Application /> }], {
        initialEntries: ['/sign-in'],
      })}
    />,
  )
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Username'), 'frontend-dev')
  await user.type(screen.getByLabelText('Password'), 'Synthetic-temporary1!')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  await user.type(
    await screen.findByLabelText('New password'),
    'Synthetic-new-password1!',
  )
  await user.type(screen.getByLabelText('Confirm password'), 'different')
  await user.click(
    screen.getByRole('button', { name: 'Set password and sign in' }),
  )
  expect(auth.confirm).not.toHaveBeenCalled()
  await user.clear(screen.getByLabelText('Confirm password'))
  await user.type(
    screen.getByLabelText('Confirm password'),
    'Synthetic-new-password1!',
  )
  await user.click(
    screen.getByRole('button', { name: 'Set password and sign in' }),
  )
  await screen.findByRole('heading', { name: 'Chat', level: 1 })
  expect(screen.queryByText('Demo access')).not.toBeInTheDocument()
})
it('restores a valid session before resolving a protected route', async () => {
  vi.mocked(auth.restore).mockResolvedValueOnce(true)
  render(
    <RouterProvider
      router={createMemoryRouter([{ path: '*', element: <Application /> }], {
        initialEntries: ['/chat'],
      })}
    />,
  )
  await screen.findByRole('heading', { name: 'Chat', level: 1 })
  expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
})
