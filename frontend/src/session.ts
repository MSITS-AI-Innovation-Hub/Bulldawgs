import { createContext, useContext } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import type { ChatThread, Draft, Turn } from './types'
export type Session = {
  checking: boolean
  signedIn: boolean
  setSignedIn: (value: boolean) => void
  drafts: Draft[]
  setDrafts: Dispatch<SetStateAction<Draft[]>>
  turns: Turn[]
  setTurns: Dispatch<SetStateAction<Turn[]>>
  chats: ChatThread[]
  setChats: Dispatch<SetStateAction<ChatThread[]>>
  activeChat: string | null
  setActiveChat: Dispatch<SetStateAction<string | null>>
  activeRun: string | null
  setActiveRun: Dispatch<SetStateAction<string | null>>
  dirty: boolean
  setDirty: Dispatch<SetStateAction<boolean>>
}
export const SessionContext = createContext<Session | null>(null)
export function useSession() {
  const session = useContext(SessionContext)
  if (!session) throw new Error('Session provider is required')
  return session
}
