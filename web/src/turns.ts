import { ApiError, getTurn, postAnswer, postChat, postRetry, type TurnReply } from '@/api/client'
import type { ChatOut } from '@/api/types'

export interface SentMessage {
  key: string
  text: string
  questionId: number | null
}

export type Start = 'send' | 'ask' | 'retry'

export class NotDelivered extends Error {}

const PAUSES_MS = [1000, 2000, 5000]

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    setTimeout(() => (signal.aborted ? reject(signal.reason) : resolve()), ms)
  })
}

function mayHaveArrived(error: unknown): boolean {
  return !(error instanceof ApiError) || error.status >= 500
}

function post({ key, text, questionId }: SentMessage): Promise<TurnReply> {
  return questionId === null ? postChat(text, key) : postAnswer(questionId, text, key)
}

async function deliver(sent: SentMessage, signal: AbortSignal): Promise<TurnReply> {
  for (let resent = 0; ; resent++) {
    try {
      return await post(sent)
    } catch (error) {
      if (!mayHaveArrived(error)) throw error
      if (resent === PAUSES_MS.length) throw new NotDelivered()
      await sleep(PAUSES_MS[resent], signal)
    }
  }
}

async function ask(sent: SentMessage, afterMs: number, signal: AbortSignal): Promise<TurnReply> {
  await sleep(afterMs, signal)
  for (let failed = 0; ; failed++) {
    try {
      return await getTurn(sent.key)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) throw error
      if (error instanceof ApiError && error.status === 404) return deliver(sent, signal)
      await sleep(PAUSES_MS[Math.min(failed, PAUSES_MS.length - 1)], signal)
    }
  }
}

async function begin(sent: SentMessage, start: Start, signal: AbortSignal): Promise<TurnReply> {
  if (start === 'send') return deliver(sent, signal)
  if (start === 'ask') return { askAgainAfterMs: 0 }

  try {
    return await postRetry(sent.key)
  } catch (error) {
    if (!mayHaveArrived(error)) throw error
    return { askAgainAfterMs: PAUSES_MS[0] }
  }
}

export async function answerTo(
  sent: SentMessage,
  start: Start,
  signal: AbortSignal,
  onAccepted: () => void,
): Promise<ChatOut> {
  let reply = await begin(sent, start, signal)
  onAccepted()
  while ('askAgainAfterMs' in reply) reply = await ask(sent, reply.askAgainAfterMs, signal)
  return reply.out
}
