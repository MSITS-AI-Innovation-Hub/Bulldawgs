import { Amplify } from 'aws-amplify'
import {
  signIn,
  confirmSignIn,
  fetchAuthSession,
  signOut,
} from 'aws-amplify/auth'
import { cognitoUserPoolsTokenProvider } from 'aws-amplify/auth/cognito'
import { sessionStorage } from 'aws-amplify/utils'
import config from './config'
import { demoCredentials } from './mock'

export const demoMode = import.meta.env.VITE_API_MODE === 'demo'
Amplify.configure({
  Auth: {
    Cognito: {
      userPoolId: config.user_pool_id,
      userPoolClientId: config.client_id,
    },
  },
})
cognitoUserPoolsTokenProvider.setKeyValueStorage(sessionStorage)
export const auth = {
  async login(username: string, password: string) {
    if (demoMode) {
      if (
        username !== demoCredentials.username ||
        password !== demoCredentials.password
      )
        throw new Error('Incorrect demo credentials.')
      return 'DONE'
    }
    return (
      await signIn({
        username,
        password,
        options: { authFlowType: 'USER_SRP_AUTH' },
      })
    ).nextStep.signInStep
  },
  async confirm(password: string) {
    return (await confirmSignIn({ challengeResponse: password })).nextStep
      .signInStep
  },
  async token(forceRefresh = false) {
    const token = (
      await fetchAuthSession({ forceRefresh })
    ).tokens?.accessToken.toString()
    if (!token) throw new Error('Please sign in again.')
    return token
  },
  async restore() {
    if (demoMode) return false
    try {
      await auth.token()
      return true
    } catch {
      return false
    }
  },
  async logout() {
    if (!demoMode) await signOut()
  },
}
export function authMessage(error: unknown) {
  const name = error instanceof Error ? error.name : ''
  if (name === 'NotAuthorizedException' || name === 'UserNotFoundException')
    return 'Incorrect username or password, or temporary password expired. Contact the account administrator if needed.'
  if (name === 'InvalidPasswordException')
    return 'Use at least 14 characters with uppercase, lowercase, numbers, and symbols.'
  if (name === 'LimitExceededException' || name === 'TooManyRequestsException')
    return 'Too many attempts. Please try again later.'
  if (name === 'NetworkError' || name === 'TypeError')
    return 'Unable to connect. Please try again.'
  return demoMode && error instanceof Error
    ? error.message
    : 'Sign-in could not be completed. Try again or contact the account administrator.'
}
