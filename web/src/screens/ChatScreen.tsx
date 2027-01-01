// 채팅 화면 (U5, 결정 D·E·L) — 챗봇형 대화 UI + 응답 아래 확인 칩.
// 서버가 준 문자열(reply · question · options)은 고치지 않고 그대로 보여 준다 (원칙7).
// 이 파일이 만드는 문장은 아래 NOTICE 의 오류·빈 상태 안내와 링크 글자뿐이다.
// 대화 기록은 서버가 계정에 묶어 보관한다(P9b) — 마운트 때 `GET /chat/history` 로 불러와 오래된 것 → 최근 순으로 보여 준다.
// 미답변 칩은 `GET /questions/pending` 이 원천이고, 기록의 질문 줄(question_id)에 같은 번호의 칩을 붙인다.
import { useCallback, useEffect, useEffectEvent, useRef, useState, type KeyboardEvent } from 'react'
import { SendIcon } from 'lucide-react'
import { ApiError, getChatHistory, getPendingQuestions, isNoticeRequiredError } from '@/api/client'
import type { ChatHistoryItemOut, ChatOut, ChatPendingQuestionOut, StoredOut, TurnOut } from '@/api/types'
import { useAccountId, useNoticeRequired } from '@/auth'
import NoticePanel, { NOTICE_LOCK_ID } from '@/components/NoticePanel'
import { notifyPersonsChanged } from '@/components/PersonsProvider'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { HREF } from '@/routes'
import { answerTo, NotDelivered, type SentMessage, type Start } from '@/turns'
import { dropUnsent, keepUnsent, unsentOf } from '@/unsent'

/** 프론트가 만드는 고정 안내 문장(오류·빈 상태). 서버 메시지가 아니다. */
export const NOTICE = {
  empty: '메시지를 입력해 대화를 시작하세요.',
  failed: '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
  questionClosed: '이미 답했거나 만료된 질문이에요.',
  restoreFailed: '이전에 남은 질문을 불러오지 못했어요.',
  historyFailed: '이전 대화를 불러오지 못했어요.',
  personsLink: '인물 카드 보기',
  answering: '답을 만드는 중',
  notAnswered: '답하지 못했어요',
  retry: '다시 시도',
  retryExpired: '답하지 못했어요. 하루가 지나 다시 시도할 수 없으니 새로 보내 주세요.',
  unsent: '보내지 못했어요',
  resend: '다시 보내기',
  tooMany: '앞에 보낸 말에 아직 답하고 있어요. 답이 오면 다시 보내 주세요.',
} as const

/** 입력창 자동 높이의 상한(px). */
const INPUT_MAX_HEIGHT = 160

interface QuestionState {
  id: number
  options: string[]
  /** 누른 칩(= options 의 문자열). 없으면 아직 안 눌림. */
  selected: string | null
  /** 409 로 닫힌 질문 — 칩 전부 비활성. */
  closed: boolean
  notice: string | null
}

type Progress = 'sending' | 'unsent' | 'answering' | 'answered' | 'failed' | 'expired'

const TROUBLE: Partial<Record<Progress, { text: string; again?: { label: string; start: Start } }>> = {
  unsent: { text: NOTICE.unsent, again: { label: NOTICE.resend, start: 'send' } },
  failed: { text: NOTICE.notAnswered, again: { label: NOTICE.retry, start: 'retry' } },
  expired: { text: NOTICE.retryExpired },
}

interface SentTurn {
  key: string
  questionId: number | null
  progress: Progress
}

interface Message {
  key: number
  role: 'user' | 'bot'
  text: string
  turn?: SentTurn
  question?: QuestionState
  /** 카드 화면으로 가는 링크를 붙일지(저장된 인물·사건이 있을 때). */
  link?: boolean
}

function hasStored(stored: StoredOut | null): boolean {
  return stored !== null && (stored.persons > 0 || stored.events > 0)
}

function toQuestion(q: ChatPendingQuestionOut): QuestionState {
  return { id: q.question_id, options: q.options, selected: null, closed: false, notice: null }
}

function failureOf({ retry_until }: TurnOut): Progress {
  return retry_until !== null && Date.parse(retry_until) > Date.now() ? 'failed' : 'expired'
}

function progressOf(turn: TurnOut): Progress {
  if (turn.status === 'done') return 'answered'
  return turn.status === 'failed' ? failureOf(turn) : 'answering'
}

function toHistoryMessage(
  item: ChatHistoryItemOut,
  pending: Map<number, ChatPendingQuestionOut>,
  attached: Set<number>,
  key: number,
): Message {
  if (item.role === 'user') {
    const turn = item.turn && { key: item.turn.key, questionId: item.question_id, progress: progressOf(item.turn) }
    return { key, role: 'user', text: item.content, turn: turn ?? undefined }
  }
  const q = item.question_id === null ? undefined : pending.get(item.question_id)
  if (q && !attached.has(q.question_id)) {
    attached.add(q.question_id)
    return { key, role: 'bot', text: item.content, question: toQuestion(q) }
  }
  return { key, role: 'bot', text: item.content }
}

function Answering() {
  return (
    <div className="flex items-center gap-1 py-2 text-sm text-muted-foreground" role="status" data-testid="typing">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="size-1.5 animate-bounce rounded-full bg-muted-foreground"
          style={{ animationDelay: `${i * 150}ms` }}
        />
      ))}
      <span className="ml-1">{NOTICE.answering}</span>
    </div>
  )
}

function UserMessage({
  message,
  noticeLocked,
  onAgain,
}: {
  message: Message
  noticeLocked: boolean
  onAgain: (sent: SentMessage, start: Start) => void
}) {
  const { key, text, turn } = message
  const trouble = turn && TROUBLE[turn.progress]
  const again = trouble?.again
  return (
    <div className="space-y-1">
      <div className="flex justify-end">
        <div
          id={`message-${key}`}
          data-role="user"
          className="max-w-[80%] whitespace-pre-wrap rounded-2xl bg-foreground px-4 py-2 text-background"
        >
          {text}
        </div>
      </div>
      {(turn?.progress === 'sending' || turn?.progress === 'answering') && <Answering />}
      {trouble && (
        <div className="flex items-center justify-end gap-2 text-sm text-muted-foreground">
          <p role="status">{trouble.text}</p>
          {again && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              aria-describedby={`message-${key}`}
              disabled={noticeLocked}
              onClick={() => onAgain({ key: turn.key, text, questionId: turn.questionId }, again.start)}
            >
              {again.label}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function QuestionChips({
  question,
  noticeLocked,
  onPick,
}: {
  question: QuestionState
  noticeLocked: boolean
  onPick: (questionId: number, option: string) => void
}) {
  const locked = question.closed || question.selected !== null || noticeLocked
  return (
    <div className="mt-2" data-testid={`chips-${question.id}`}>
      <div className="flex flex-wrap gap-2">
        {question.options.map((option, i) => {
          const pressed = question.selected === option
          return (
            <Button
              key={`${i}-${option}`}
              type="button"
              size="sm"
              className="h-auto min-h-11 max-w-full py-2 text-left whitespace-normal"
              variant={pressed ? 'default' : 'outline'}
              aria-pressed={pressed}
              disabled={locked}
              onClick={() => onPick(question.id, option)}
            >
              {option}
            </Button>
          )
        })}
      </div>
      {question.notice && (
        <p role="status" className="mt-1 text-sm text-muted-foreground">
          {question.notice}
        </p>
      )}
    </div>
  )
}

export default function ChatScreen() {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const noticeLocked = useNoticeRequired()
  const account = useAccountId()
  const sending = messages.some((m) => m.turn?.progress === 'sending' && m.turn.questionId === null)
  const nextKey = useRef(1)
  const leaving = useRef(new AbortController())
  const saidHere = useRef(new Set<string>())
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const wasLocked = useRef(noticeLocked)
  useEffect(() => {
    if (wasLocked.current && !noticeLocked) inputRef.current?.focus()
    wasLocked.current = noticeLocked
  }, [noticeLocked])

  const newKey = () => nextKey.current++

  const patchQuestion = useCallback((questionId: number, patch: Partial<QuestionState>) => {
    setMessages((prev) =>
      prev.map((m) =>
        m.question && m.question.id === questionId ? { ...m, question: { ...m.question, ...patch } } : m,
      ),
    )
  }, [])

  const setProgress = useCallback((turnKey: string, progress: Progress) => {
    setMessages((prev) => prev.map((m) => (m.turn?.key === turnKey ? { ...m, turn: { ...m.turn, progress } } : m)))
  }, [])

  const resume = useEffectEvent((sent: SentMessage) => void follow(sent, 'ask'))

  useEffect(() => {
    const controller = new AbortController()
    leaving.current = controller
    const unsent = unsentOf(account)
    Promise.allSettled([getChatHistory(), getPendingQuestions()]).then(([history, pending]) => {
      if (controller.signal.aborted) return
      const pendingList = pending.status === 'fulfilled' ? pending.value : []
      const byId = new Map(pendingList.map((q) => [q.question_id, q]))
      const attached = new Set<number>()
      const fromHistory = (history.status === 'fulfilled' ? history.value : [])
        .filter((item, i, all) => {
          const turn = item.role === 'user' ? item.turn : all[i - 1]?.turn
          return !turn || !saidHere.current.has(turn.key)
        })
        .map((item) => toHistoryMessage(item, byId, attached, newKey()))
      const received = new Set(fromHistory.map((m) => m.turn?.key))
      const stillUnsent: SentMessage[] = []
      for (const sent of unsent) {
        const answerable = sent.questionId === null || byId.has(sent.questionId)
        if (!received.has(sent.key) && answerable) stillUnsent.push(sent)
        else if (received.has(sent.key) || pending.status === 'fulfilled') dropUnsent(sent.key)
      }
      setMessages((prev) => {
        const have = new Set(prev.flatMap((m) => (m.question ? [m.question.id] : [])))
        const restored = pendingList
          .filter((q) => !attached.has(q.question_id) && !have.has(q.question_id))
          .map<Message>((q) => ({ key: newKey(), role: 'bot', text: q.question, question: toQuestion(q) }))
        const notYetSent = stillUnsent.map<Message>(({ key, text, questionId }) => ({
          key: newKey(),
          role: 'user',
          text,
          turn: { key, questionId, progress: 'unsent' },
        }))
        const head = [...restored, ...fromHistory, ...notYetSent]
        return head.length ? [...head, ...prev] : prev
      })
      for (const { text, questionId } of stillUnsent) {
        if (questionId !== null) patchQuestion(questionId, { selected: text })
      }
      for (const { text, turn } of fromHistory) {
        if (turn?.progress === 'answering') resume({ key: turn.key, text, questionId: turn.questionId })
      }
      setHistoryLoaded(true)
      if (history.status === 'rejected') setNotice(NOTICE.historyFailed)
      else if (pending.status === 'rejected') setNotice(NOTICE.restoreFailed)
    })
    return () => controller.abort()
  }, [account, patchQuestion])

  const last = messages.at(-1)
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [last?.key, last?.turn?.progress])

  const resizeInput = () => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, INPUT_MAX_HEIGHT)}px`
  }

  function showAnswer(turnKey: string, out: ChatOut) {
    if (out.turn.status === 'failed') {
      setProgress(turnKey, failureOf(out.turn))
      return
    }
    if (out.stored && out.stored.persons > 0) notifyPersonsChanged()
    const answer: Message = {
      key: newKey(),
      role: 'bot',
      text: out.reply ?? '',
      question: out.pending_question?.status === 'pending' ? toQuestion(out.pending_question) : undefined,
      link: hasStored(out.stored),
    }
    setMessages((prev) =>
      prev
        .filter((m) => !answer.question || m.question?.id !== answer.question.id)
        .flatMap((m) =>
          m.turn?.key === turnKey ? [{ ...m, turn: { ...m.turn, progress: 'answered' } }, answer] : [m],
        ),
    )
  }

  function takeBack({ key, text, questionId }: SentMessage, error: ApiError) {
    dropUnsent(key)
    setMessages((prev) => prev.filter((m) => m.turn?.key !== key))
    if (questionId === null) {
      setDraft((current) => (current === '' ? text : `${text}\n${current}`))
      requestAnimationFrame(resizeInput)
    } else if ([404, 409, 422].includes(error.status)) {
      patchQuestion(questionId, { selected: null, closed: true, notice: NOTICE.questionClosed })
      return
    } else {
      patchQuestion(questionId, { selected: null })
    }
    if (error.status === 429) setNotice(NOTICE.tooMany)
    else if (!isNoticeRequiredError(error)) setNotice(NOTICE.failed)
  }

  function keepFailed(sent: SentMessage, error: ApiError) {
    setProgress(sent.key, error.status === 409 ? 'expired' : 'failed')
    if (error.status !== 409 && !isNoticeRequiredError(error)) setNotice(NOTICE.failed)
  }

  async function follow(sent: SentMessage, start: Start) {
    const { signal } = leaving.current
    setProgress(sent.key, start === 'send' ? 'sending' : 'answering')
    try {
      const out = await answerTo(sent, start, signal, () => {
        dropUnsent(sent.key)
        setProgress(sent.key, 'answering')
      })
      showAnswer(sent.key, out)
    } catch (error) {
      if (signal.aborted || (error instanceof ApiError && error.status === 401)) return
      if (error instanceof NotDelivered) setProgress(sent.key, 'unsent')
      else if (!(error instanceof ApiError)) throw error
      else if (start === 'retry') keepFailed(sent, error)
      else takeBack(sent, error)
    }
  }

  function again(sent: SentMessage, start: Start) {
    setNotice(null)
    void follow(sent, start)
  }

  function say(text: string, questionId: number | null) {
    const sent: SentMessage = { key: crypto.randomUUID(), text, questionId }
    saidHere.current.add(sent.key)
    keepUnsent(account, sent)
    setNotice(null)
    setMessages((prev) => [
      ...prev,
      { key: newKey(), role: 'user', text, turn: { key: sent.key, questionId, progress: 'sending' } },
    ])
    void follow(sent, 'send')
  }

  function send() {
    const text = draft.trim()
    if (noticeLocked || !text || sending) return
    setDraft('')
    requestAnimationFrame(resizeInput)
    say(text, null)
  }

  function pick(questionId: number, option: string) {
    if (noticeLocked) return
    patchQuestion(questionId, { selected: option, notice: null })
    say(option, questionId)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    }
  }

  return (
    <section aria-labelledby="screen-title" data-screen="chat" className="mx-auto flex h-full max-w-3xl flex-col">
      <h1 id="screen-title" className="sr-only">
        채팅
      </h1>

      <div
        ref={listRef}
        role={historyLoaded ? 'log' : undefined}
        aria-label={historyLoaded ? '대화' : undefined}
        className="-mx-1.5 min-h-0 flex-1 space-y-4 overflow-y-auto px-1.5 pb-4"
        data-testid="message-list"
      >
        {messages.length === 0 && (
          <p className="pt-8 text-center text-muted-foreground">{NOTICE.empty}</p>
        )}
        {messages.map((m) =>
          m.role === 'user' ? (
            <UserMessage key={m.key} message={m} noticeLocked={noticeLocked} onAgain={again} />
          ) : (
            <div key={m.key} data-role="bot" className="max-w-[90%]">
              <p className="whitespace-pre-wrap">{m.text}</p>
              {m.link && (
                <a href={HREF.persons} className="inline-flex min-h-11 items-center text-sm text-primary underline">
                  {NOTICE.personsLink}
                </a>
              )}
              {m.question && <QuestionChips question={m.question} noticeLocked={noticeLocked} onPick={pick} />}
            </div>
          ),
        )}
      </div>

      {noticeLocked && <NoticePanel />}

      <div className="shrink-0 pt-2">
        {notice && (
          <p role="alert" className="pb-2 text-sm text-destructive">
            {notice}
          </p>
        )}
        <div className="flex items-end gap-2 rounded-2xl border border-input bg-card p-1.5 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-ring focus-within:outline-solid">
          <textarea
            ref={inputRef}
            value={draft}
            rows={1}
            aria-label="메시지 입력"
            disabled={noticeLocked}
            aria-describedby={noticeLocked ? NOTICE_LOCK_ID : undefined}
            onChange={(e) => {
              setDraft(e.target.value)
              resizeInput()
            }}
            onKeyDown={onKeyDown}
            className={cn(
              'max-h-40 min-h-11 flex-1 resize-none bg-transparent px-2 py-2 outline-none',
              'placeholder:text-muted-foreground',
            )}
          />
          <Button
            type="button"
            size="icon"
            aria-label="보내기"
            disabled={noticeLocked || sending || draft.trim() === ''}
            onClick={send}
          >
            <SendIcon />
          </Button>
        </div>
      </div>
    </section>
  )
}
