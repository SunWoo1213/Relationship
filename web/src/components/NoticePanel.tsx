// 재고지 안내 영역 (CR-009 · D20 ⑤ · 사용자 결정 27·28). 채팅 화면 안 대화 목록과 입력 칸 사이에 놓인다.
// 화면 전체를 덮는 모달이 아니다 — 닫기·Esc·배경 덮기·inert 가 없고, 대화 목록은 그대로 읽을 수 있다.
// 글자는 D20 확정 문구 그대로(`privacyNotice.ts`). 동의 실패 안내(결정 28)는 새 문구가 아니라 기존 `AUTH_NOTICE.failed` 를 가져다 쓴다.
// 동의는 사용자가 버튼을 눌러야만 간다 — 자동 재전송은 없다.
import { useEffect, useRef, useState } from 'react'
import { postPrivacyNotice } from '@/api/client'
import { useAuth } from '@/auth'
import { Button } from '@/components/ui/button'
import { PRIVACY_NOTICE } from '@/lib/privacyNotice'
import { AUTH_NOTICE } from '@/screens/AuthScreen'

/** 잠긴 입력 칸의 `aria-describedby` 가 가리키는 잠금 안내 문장의 id. */
export const NOTICE_LOCK_ID = 'notice-panel-lock'

export default function NoticePanel() {
  const { noticeAccepted } = useAuth()
  const [failed, setFailed] = useState(false)
  const inFlight = useRef(false)
  const titleRef = useRef<HTMLHeadingElement>(null)

  // 안내 영역이 나타날 때 포커스를 제목으로 — 화면 낭독기가 안내를 읽기 시작하고, 잠긴 입력 칸의 포커스가 BODY 로 떨어지지 않는다.
  // 동의 버튼으로 옮기지 않는다: 문장을 보내며 누른 Enter 가 이어져 동의가 기록되면 안 된다(동의는 사용자가 읽고 고른 것).
  useEffect(() => {
    titleRef.current?.focus()
  }, [])

  async function onAccept() {
    if (inFlight.current) return // 요청 중 다시 눌러도 1회
    inFlight.current = true
    setFailed(false) // 다시 누르면 실패 줄을 지운 뒤 요청한다
    try {
      await postPrivacyNotice()
      noticeAccepted()
    } catch {
      // 401 은 기존 전역 신호가 관문으로 돌려보낸다. 그 밖(5xx·네트워크)은 안내 영역을 그대로 두고 한 줄 알린다.
      setFailed(true)
    } finally {
      inFlight.current = false
    }
  }

  return (
    <section
      aria-labelledby="notice-panel-title"
      aria-describedby="notice-panel-paragraph"
      data-testid="notice-panel"
      className="mb-2 flex max-h-[50dvh] shrink-0 flex-col gap-3 rounded-lg border bg-card p-4"
    >
      <h2
        id="notice-panel-title"
        ref={titleRef}
        tabIndex={-1}
        className="rounded-sm text-lg font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        {PRIVACY_NOTICE.panelTitle}
      </h2>
      {/* 좁은 화면(M2-1): 스크롤은 이 문단에만 둔다. 제목·잠금 안내·실패 줄·버튼은 스크롤 밖이라 항상 보인다. 키보드로도 넘길 수 있게 tabIndex 0. */}
      <p id="notice-panel-paragraph" tabIndex={0} className="min-h-0 overflow-y-auto text-sm">
        {PRIVACY_NOTICE.paragraph}
      </p>
      <p id={NOTICE_LOCK_ID} className="text-sm font-medium">
        {PRIVACY_NOTICE.panelLock}
      </p>
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          {AUTH_NOTICE.failed}
        </p>
      )}
      <Button type="button" onClick={() => void onAccept()}>
        {PRIVACY_NOTICE.panelButton}
      </Button>
    </section>
  )
}
