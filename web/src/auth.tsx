// 로그인 상태 (P9b U6, 결정 L — 관문 방식). 해시 라우트를 더하지 않고, `GET /auth/me` 결과로 화면을 가른다.
// 200 → 지금의 앱 틀(채팅·인물·브리핑), 401 → 로그인·가입 화면. 로그인 뒤에 어떤 요청이든 401 을 받으면
// (쿠키 만료·삭제) 같은 관문으로 돌아온다. 비밀번호는 이 파일을 지나가지 않는다 — 화면 컴포넌트의 입력 상태뿐이다.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, getMe, logout, onNoticeRequired, onUnauthorized } from '@/api/client'
import type { MeOut } from '@/api/types'
import { getCurrentPushEndpoint } from '@/push'
import { clearLegacySessionId } from '@/session'
import { clearUnsent } from '@/unsent'

export type AuthState =
  | { status: 'loading' }
  | { status: 'anonymous' }
  /** `/auth/me` 가 401 도 200 도 아니다(서버 연결 실패·5xx) — 로그인 화면을 보이지 않고 다시 시도하게 한다. */
  | { status: 'error' }
  /** `noticeRequired` — CR-009 전송 고지 동의 필요. `true` 일 때만 전송 자리 세 곳을 잠그고 채팅 화면에 안내 영역을 둔다. */
  | { status: 'user'; id: string; username: string; nickname: string; noticeRequired: boolean }

export interface AuthApi {
  state: AuthState
  /** 전송 고지에 동의했다(`POST /auth/privacy-notice` 204 뒤) — 안내 영역을 걷고 잠금을 푼다. */
  noticeAccepted: () => void
  /** 로그인·가입이 성공했다 — 관문을 연다. 옛 localStorage 세션 키도 이때 한 번 지운다. */
  signedIn: (me: MeOut) => void
  /** 로그아웃. 푸시 구독이 있으면 endpoint 를 함께 보낸다. 서버가 401 이어도 "이미 로그아웃됨" 으로 관문. 그 밖의 실패는 던진다. */
  signOut: () => Promise<void>
  /** `error` 상태에서 `/auth/me` 를 다시 부른다. */
  retry: () => void
}

/** `notice_required` 가 정확히 `true` 일 때만 잠금 대상이다(필드가 없거나 false 면 아니다). */
function userState(me: MeOut): AuthState {
  return { status: 'user', id: me.id, username: me.username, nickname: me.nickname, noticeRequired: me.notice_required === true }
}

const AuthContext = createContext<AuthApi | null>(null)

export function useAuth(): AuthApi {
  const api = useContext(AuthContext)
  if (!api) throw new Error('AuthProvider 안에서만 쓸 수 있다')
  return api
}

/**
 * 전송 잠금 값(CR-009 · D20 결정 27) — 채팅 입력·칩 답변·"지금 브리핑" 세 자리가 읽는다.
 * 공급자 밖에서는 `false` 다(`useAuth` 와 달리 던지지 않는다): 화면만 그리는 시험이 공급자 없이도 돌고,
 * 실제 앱은 언제나 `AuthProvider` 안이다. 그때도 서버의 403 이 전송을 막는다.
 */
export function useNoticeRequired(): boolean {
  const api = useContext(AuthContext)
  return api !== null && api.state.status === 'user' && api.state.noticeRequired
}

export function useAccountId(): string | null {
  const state = useContext(AuthContext)?.state
  return state?.status === 'user' ? state.id : null
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })
  // 먼저 보낸 요청의 늦은 응답이 나중 상태를 덮지 않게 한다.
  const latest = useRef(0)

  const fetchMe = useCallback(() => {
    const mine = ++latest.current
    getMe().then(
      (me) => {
        if (mine === latest.current) setState(userState(me))
      },
      (error: unknown) => {
        if (mine !== latest.current) return
        setState(error instanceof ApiError && error.status === 401 ? { status: 'anonymous' } : { status: 'error' })
      },
    )
  }, [])

  useEffect(() => {
    fetchMe()
  }, [fetchMe])

  useEffect(() => {
    if (state.status === 'anonymous') clearUnsent()
  }, [state.status])

  // 로그인한 뒤 어떤 호출이든 401 을 받으면 관문으로.
  useEffect(
    () =>
      onUnauthorized(() => {
        latest.current++ // 진행 중이던 `/auth/me` 응답이 이 상태를 덮지 않게
        setState({ status: 'anonymous' })
      }),
    [],
  )

  // 미동의 계정의 호출이 403 notice_required 를 받으면 잠근다(채팅 화면이면 안내 영역이 바로 보인다).
  useEffect(
    () =>
      onNoticeRequired(() => {
        setState((prev) => (prev.status === 'user' ? { ...prev, noticeRequired: true } : prev))
      }),
    [],
  )

  const noticeAccepted = useCallback(() => {
    setState((prev) => (prev.status === 'user' ? { ...prev, noticeRequired: false } : prev))
  }, [])

  const signedIn = useCallback((me: MeOut) => {
    clearLegacySessionId()
    latest.current++
    setState(userState(me))
  }, [])

  const signOut = useCallback(async () => {
    const endpoint = await getCurrentPushEndpoint()
    await logout(endpoint)
    latest.current++
    setState({ status: 'anonymous' })
  }, [])

  const retry = useCallback(() => {
    setState({ status: 'loading' })
    fetchMe()
  }, [fetchMe])

  return <AuthContext.Provider value={{ state, noticeAccepted, signedIn, signOut, retry }}>{children}</AuthContext.Provider>
}
