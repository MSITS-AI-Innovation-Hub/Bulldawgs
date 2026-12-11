import { Button, Card, Heading, Input, Text } from '../components/ui'
import { useRef, useState } from 'react'
import { auth, authMessage, demoMode } from '../auth'
import { demoCredentials } from '../mock'
import { useSession } from '../session'
export default function SignIn() {
  const { setSignedIn } = useSession()
  const [challenge, setChallenge] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)
  return (
    <Card className="signin-card" aria-labelledby="signin-title">
      <div className="signin-brand">
        PI Assistant <span>Program Integrity</span>
      </div>
      <Heading as="h1" id="signin-title">{challenge ? 'Set new password' : 'Sign in'}</Heading>
      <form
        key={String(challenge)}
        noValidate
        onSubmit={async (event) => {
          event.preventDefault()
          if (lock.current) return
          const data = new FormData(event.currentTarget)
          const password = String(data.get('password') || '')
          if (!password || !data.get(challenge ? 'confirm' : 'username')) {
            setError('Both fields are required.')
            return
          }
          if (
            challenge &&
            (password !== data.get('confirm') ||
              !/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{14,}$/.test(
                password,
              ))
          ) {
            setError(
              'Passwords must match and contain 14 or more characters, uppercase, lowercase, numbers, and symbols.',
            )
            return
          }
          lock.current = true
          setBusy(true)
          setError('')
          try {
            const step = challenge
              ? await auth.confirm(password)
              : await auth.login(String(data.get('username')), password)
            if (step === 'DONE') setSignedIn(true)
            else if (step === 'CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED')
              setChallenge(true)
            else {
              setChallenge(false)
              setError(
                'This account requires an unsupported sign-in step. Contact the account administrator.',
              )
            }
          } catch (cause) {
            setError(authMessage(cause))
          } finally {
            lock.current = false
            setBusy(false)
          }
        }}
      >
        {!challenge && (
          <>
            <label htmlFor="username">Username</label>
            <Input
              id="username"
              name="username"
              autoComplete="username"
              required
              disabled={busy}
            />
          </>
        )}
        <label htmlFor="password">
          {challenge ? 'New password' : 'Password'}
        </label>
        <Input
          key={String(challenge)}
          autoFocus={challenge}
          id="password"
          name="password"
          type="password"
          autoComplete={challenge ? 'new-password' : 'current-password'}
          required
          disabled={busy}
          aria-describedby="signin-error"
        />
        {challenge && (
          <>
            <label htmlFor="confirm">Confirm password</label>
            <Input
              id="confirm"
              name="confirm"
              type="password"
              autoComplete="new-password"
              required
              disabled={busy}
            />
          </>
        )}
        <Text tone="error" role="alert" id="signin-error">
          {error}
        </Text>
        <Button disabled={busy} type="submit">
          {busy
            ? 'Please wait…'
            : challenge
              ? 'Set password and sign in'
              : 'Sign in'}
        </Button>
        {challenge && (
          <Button
            type="button"
            variant="secondary"
            disabled={busy}
            onClick={() => {
              setChallenge(false)
              setError('')
            }}
          >
            Back to sign in
          </Button>
        )}
      </form>
      {demoMode && (
        <details className="demo-access">
          <summary>Demo access</summary>
          <p>
            {demoCredentials.username} / {demoCredentials.password}
          </p>
        </details>
      )}
    </Card>
  )
}
