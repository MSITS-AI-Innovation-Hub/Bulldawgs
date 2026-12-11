import { Button } from './components/ui'
import { auth, demoMode } from './auth'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createBrowserRouter,
  Navigate,
  NavLink,
  Route,
  RouterProvider,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router-dom'
import { initialDrafts } from './mock'
import { SessionContext, useSession } from './session'
import type { ChatThread, Draft, Turn } from './types'
import SignIn from './pages/SignIn'
import Chat from './pages/Chat'
import Documents from './pages/Documents'
import Runbooks from './pages/Runbooks'
import DesignSystem from './pages/DesignSystem'
import './App.css'
function Shell() {
  const session = useSession()
  const location = useLocation()
  const navigate = useNavigate()
  const main = useRef<HTMLElement>(null)
  const title =
    location.pathname === '/documents'
      ? 'Document review'
      : location.pathname === '/chat'
        ? 'Chat'
        : location.pathname === '/design-system'
          ? 'Design system'
          : 'Sign in'
  useEffect(() => {
    document.title = `${title} · Program Integrity`
    main.current?.focus()
  }, [title])
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (session.dirty) event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [session.dirty])
  const canLeave = () =>
    !session.dirty || window.confirm('Discard unsaved section edits?')
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      {session.signedIn && (
        <>
          <header className="site-header">
            <div className="brand">
              <div>
                <strong>PI Assistant</strong>
                <span>Program Integrity{demoMode ? ' · Demo' : ''}</span>
              </div>
            </div>
            {session.signedIn && (
              <nav aria-label="Main navigation">
                <NavLink to="/chat">Chat</NavLink>
                <NavLink to="/documents">Documents</NavLink>
                <Button
                  variant="quiet"
                  onClick={() => {
                    if (canLeave()) {
                      session.setSignedIn(false)
                      void auth.logout().catch(() => {})
                      session.setDrafts(initialDrafts())
                      session.setTurns([])
                      session.setChats([])
                      session.setActiveChat(null)
                      session.setDirty(false)
                      navigate('/sign-in')
                    }
                  }}
                >
                  Sign out
                </Button>
              </nav>
            )}
          </header>
        </>
      )}
      <main
        id="main"
        className={
          !session.signedIn
            ? 'signin-main'
            : location.pathname === '/chat'
              ? 'chat-main'
              : 'documents-main'
        }
        tabIndex={-1}
        ref={main}
      >
        {session.checking ? (
          <p role="status">Checking session…</p>
        ) : (
          <Routes>
            <Route
              path="/sign-in"
              element={
                session.signedIn ? <Navigate to="/chat" replace /> : <SignIn />
              }
            />
            <Route
              path="/chat"
              element={
                session.signedIn ? <Chat /> : <Navigate to="/sign-in" replace />
              }
            />
            <Route
              path="/documents"
              element={
                session.signedIn ? (
                  demoMode ? (
                    <Documents />
                  ) : (
                    <Runbooks />
                  )
                ) : (
                  <Navigate to="/sign-in" replace />
                )
              }
            />
            <Route
              path="/design-system"
              element={
                session.signedIn ? <DesignSystem /> : <Navigate to="/sign-in" replace />
              }
            />
            <Route
              path="*"
              element={
                <Navigate
                  to={session.signedIn ? '/chat' : '/sign-in'}
                  replace
                />
              }
            />
          </Routes>
        )}
      </main>
    </>
  )
}
export function Application() {
  const [signedIn, updateSignedIn] = useState(false)
  const [drafts, setDrafts] = useState<Draft[]>(initialDrafts)
  const [turns, setTurns] = useState<Turn[]>([])
  const [chats, setChats] = useState<ChatThread[]>([])
  const [activeChat, setActiveChat] = useState<string | null>(null)
  const [activeRun, setActiveRun] = useState<string | null>(null)
  const [dirty, setDirty] = useState(false)
  const setSignedIn = useCallback((value: boolean) => {
    updateSignedIn(value)
    if (!value) {
      setDrafts(initialDrafts())
      setTurns([])
      setChats([])
      setActiveChat(null)
      setActiveRun(null)
      setDirty(false)
    }
  }, [])
  const [checking, setChecking] = useState(true)
  useEffect(() => {
    let mounted = true
    void auth.restore().then((ok) => {
      if (mounted) {
        setSignedIn(ok)
        setChecking(false)
      }
    })
    return () => {
      mounted = false
    }
  }, [setSignedIn])
  return (
    <SessionContext
      value={{
        checking,
        signedIn,
        setSignedIn,
        drafts,
        setDrafts,
        turns,
        setTurns,
        chats,
        setChats,
        activeChat,
        setActiveChat,
        activeRun,
        setActiveRun,
        dirty,
        setDirty,
      }}
    >
      <Shell />
    </SessionContext>
  )
}
const router = createBrowserRouter([{ path: '*', element: <Application /> }])
export default function App() {
  return <RouterProvider router={router} />
}
