// 채팅 화면 (U5, 결정 D·E·L) — 챗봇형 대화 UI + 응답 아래 확인 칩.
// 서버가 준 문자열(reply · question · options)은 고치지 않고 그대로 보여 준다 (원칙7).
// 이 파일이 만드는 문장은 아래 NOTICE 의 오류·빈 상태 안내와 링크 글자뿐이다.
// 대화 기록은 서버가 계정에 묶어 보관한다(P9b) — 마운트 때 `GET /chat/history` 로 불러와 오래된 것 → 최근 순으로 보여 준다.
// 미답변 칩은 `GET /questions/pending` 이 원천이고, 기록의 질문 줄(question_id)에 같은 번호의 칩을 붙인다.
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { SendIcon } from 'lucide-react'
import {
  getChatHistory,
  getPendingQuestions,
  isNoticeRequiredError,
  postAnswer,
  postChat,
  ApiError,
} from '@/api/client'
import type { ChatHistoryItemOut, ChatPendingQuestionOut, StoredOut } from '@/api/types'
import { useNoticeRequired } from '@/auth'
import NoticePanel, { NOTICE_LOCK_ID } from '@/components/NoticePanel'
import { notifyPersonsChanged } from '@/components/PersonsProvider'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { HREF } from '@/routes'

/** 프론트가 만드는 고정 안내 문장(오류·빈 상태). 서버 메시지가 아니다. */
export const NOTICE = {
  empty: '메시지를 입력해 대화를 시작하세요.',
  failed: '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
  questionClosed: '이미 답했거나 만료된 질문이에요.',
  restoreFailed: '이전에 남은 질문을 불러오지 못했어요.',
  historyFailed: '이전 대화를 불러오지 못했어요.',
  personsLink: '인물 카드 보기',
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

interface Message {
  key: number
  role: 'user' | 'bot'
  text: string
  question?: QuestionState
  /** 카드 화면으로 가는 링크를 붙일지(저장된 인물·사건이 있을 때). */
  link?: boolean
}

function hasStored(stored: StoredOut): boolean {
  return stored.persons > 0 || stored.events > 0
}

function toQuestion(q: ChatPendingQuestionOut): QuestionState {
  return { id: q.question_id, options: q.options, selected: null, closed: false, notice: null }
}

/**
 * 기록 한 줄 → 화면 메시지. 문장(content)은 서버가 준 그대로다.
 * assistant 줄의 question_id 가 미답변 질문과 같으면 그 질문의 칩을 붙인다(한 질문에 한 번만).
 */
function toHistoryMessage(
  item: ChatHistoryItemOut,
  pending: Map<number, ChatPendingQuestionOut>,
  attached: Set<number>,
  key: number,
): Message {
  if (item.role === 'user') return { key, role: 'user', text: item.content }
  const q = item.question_id === null ? undefined : pending.get(item.question_id)
  if (q && !attached.has(q.question_id)) {
    attached.add(q.question_id)
    return { key, role: 'bot', text: item.content, question: toQuestion(q) }
  }
  return { key, role: 'bot', text: item.content }
}

function TypingDots() {
  return (
    <div className="flex items-center gap-1 py-2" role="status" aria-label="응답 대기 중" data-testid="typing">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="size-1.5 animate-bounce rounded-full bg-muted-foreground"
          style={{ animationDelay: `${i * 150}ms` }}
        />
      ))}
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
  const [sending, setSending] = useState(false)
  const [waiting, setWaiting] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const noticeLocked = useNoticeRequired() // 채팅 입력·칩 답변 두 자리의 잠금(D20 결정 27)
  const nextKey = useRef(1)
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  // 동의로 잠금이 풀리면(true → false) 포커스를 입력 칸으로 옮긴다(R2-2). 포커스만 옮기며 자동 전송은 없다.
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

  // 진입 시 ① 대화 기록(결정 I 의 개수)을 서버 순서 그대로 채우고 ② 미답변 질문 전부를 질문별로 복원한다 (결정 E).
  // 기록의 assistant 줄 중 question_id 가 미답변 질문 번호와 같으면 그 줄에 칩을 붙인다(질문 문장이 두 번 보이지 않게).
  // 기록에 없는 미답변 질문(기록 개수 밖)은 지금까지처럼 맨 앞에 복원한다.
  useEffect(() => {
    let alive = true
    Promise.allSettled([getChatHistory(), getPendingQuestions()]).then(([history, pending]) => {
      if (!alive) return
      const pendingList = pending.status === 'fulfilled' ? pending.value : []
      const byId = new Map(pendingList.map((q) => [q.question_id, q]))
      const attached = new Set<number>()
      const fromHistory = (history.status === 'fulfilled' ? history.value : []).map<Message>((item) =>
        toHistoryMessage(item, byId, attached, newKey()),
      )
      setMessages((prev) => {
        const have = new Set(prev.flatMap((m) => (m.question ? [m.question.id] : [])))
        const restored = pendingList
          .filter((q) => !attached.has(q.question_id) && !have.has(q.question_id))
          .map<Message>((q) => ({ key: newKey(), role: 'bot', text: q.question, question: toQuestion(q) }))
        const head = [...restored, ...fromHistory]
        return head.length ? [...head, ...prev] : prev
      })
      setHistoryLoaded(true)
      // 실패는 한 줄로 알린다(R-U5-2) — 대화는 새 발화로 계속할 수 있다(입력을 막지 않는다).
      if (history.status === 'rejected') setNotice(NOTICE.historyFailed)
      else if (pending.status === 'rejected') setNotice(NOTICE.restoreFailed)
    })
    return () => {
      alive = false
    }
  }, [])

  // 새 메시지·타이핑 점이 생기면 맨 아래로.
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, waiting])

  const resizeInput = () => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, INPUT_MAX_HEIGHT)}px`
  }

  async function send() {
    const text = draft.trim()
    if (noticeLocked || !text || sending) return
    setDraft('')
    requestAnimationFrame(resizeInput)
    setNotice(null)
    const userKey = newKey()
    setMessages((prev) => [...prev, { key: userKey, role: 'user', text }])
    setSending(true)
    setWaiting((n) => n + 1)
    try {
      const out = await postChat(text)
      if (out.stored.persons > 0) notifyPersonsChanged() // 사이드바 인물 목록 다시 읽기 (R-U6-2)
      setMessages((prev) => [
        ...prev,
        {
          key: newKey(),
          role: 'bot',
          text: out.reply,
          question: out.pending_question ? toQuestion(out.pending_question) : undefined,
          link: hasStored(out.stored),
        },
      ])
    } catch (error) {
      if (isNoticeRequiredError(error)) {
        // 미동의 403 은 일반 실패가 아니라 잠금 신호다 — 서버에 저장되지 않았으므로 화면의 사용자 줄을 걷고 문장을 입력 칸에 돌려준다.
        // 안내 영역은 전역 신호로 이미 떠 있다. 자동 재전송은 없다.
        setMessages((prev) => prev.filter((m) => m.key !== userKey))
        // 응답을 기다리는 사이 사용자가 새로 친 글자가 있으면 그대로 둔다(R2-3) — 입력 칸이 비어 있을 때만 보낸 문장을 돌려준다.
        setDraft((current) => (current === '' ? text : current))
        requestAnimationFrame(resizeInput)
      } else {
        setNotice(NOTICE.failed)
      }
    } finally {
      setSending(false)
      setWaiting((n) => n - 1)
    }
  }

  async function pick(questionId: number, option: string) {
    if (noticeLocked) return
    setNotice(null)
    patchQuestion(questionId, { selected: option, notice: null })
    setWaiting((n) => n + 1)
    try {
      const out = await postAnswer(questionId, option)
      if (out.stored.persons > 0) notifyPersonsChanged()
      setMessages((prev) => [
        ...prev,
        {
          key: newKey(),
          role: 'bot',
          text: out.reply,
          question: out.pending_question ? toQuestion(out.pending_question) : undefined,
          link: hasStored(out.stored),
        },
      ])
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        // already_answered · expired — 그 질문의 칩을 비활성으로 두고 재시도하지 않는다 (결정 E).
        patchQuestion(questionId, { selected: null, closed: true, notice: NOTICE.questionClosed })
      } else if (isNoticeRequiredError(error)) {
        // 미동의 403 — 선택만 풀고 일반 실패 안내는 띄우지 않는다. 칩은 잠금 상태로 남았다가 동의 뒤 다시 누른다.
        patchQuestion(questionId, { selected: null })
      } else {
        patchQuestion(questionId, { selected: null })
        setNotice(NOTICE.failed)
      }
    } finally {
      setWaiting((n) => n - 1)
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // 한글 조합 중 Enter 는 전송이 아니다. Shift+Enter 는 줄바꿈.
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void send()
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
        {messages.length === 0 && waiting === 0 && (
          <p className="pt-8 text-center text-muted-foreground">{NOTICE.empty}</p>
        )}
        {messages.map((m) =>
          m.role === 'user' ? (
            <div key={m.key} className="flex justify-end">
              <div
                data-role="user"
                className="max-w-[80%] whitespace-pre-wrap rounded-2xl bg-foreground px-4 py-2 text-background"
              >
                {m.text}
              </div>
            </div>
          ) : (
            <div key={m.key} data-role="bot" className="max-w-[90%]">
              <p className="whitespace-pre-wrap">{m.text}</p>
              {m.link && (
                <a href={HREF.persons} className="inline-flex min-h-11 items-center text-sm text-primary underline">
                  {NOTICE.personsLink}
                </a>
              )}
              {m.question && <QuestionChips question={m.question} noticeLocked={noticeLocked} onPick={(id, o) => void pick(id, o)} />}
            </div>
          ),
        )}
        {waiting > 0 && <TypingDots />}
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
            onClick={() => void send()}
          >
            <SendIcon />
          </Button>
        </div>
      </div>
    </section>
  )
}
