import type { SentMessage } from '@/turns'

const STORAGE_KEY = 'relationship.unsent'

interface Unsent {
  owner: string | null
  messages: SentMessage[]
}

const NOTHING: Unsent = { owner: null, messages: [] }

function write(unsent: Unsent): void {
  try {
    if (unsent.messages.length === 0) window.sessionStorage.removeItem(STORAGE_KEY)
    else window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(unsent))
  } catch {
    return
  }
}

function read(): Unsent {
  try {
    return JSON.parse(window.sessionStorage.getItem(STORAGE_KEY) ?? '') as Unsent
  } catch {
    return NOTHING
  }
}

export function clearUnsent(): void {
  write(NOTHING)
}

export function unsentOf(owner: string | null): SentMessage[] {
  const unsent = read()
  if (unsent.owner === owner) return unsent.messages
  clearUnsent()
  return []
}

export function keepUnsent(owner: string | null, sent: SentMessage): void {
  write({ owner, messages: [...unsentOf(owner), sent] })
}

export function dropUnsent(key: string): void {
  const { owner, messages } = read()
  write({ owner, messages: messages.filter((sent) => sent.key !== key) })
}
