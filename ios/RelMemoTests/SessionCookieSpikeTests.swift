import Foundation
import Testing
@testable import RelMemo

// I1 스파이크. 시뮬레이터 안에서 로컬 백엔드에 로그인한다. 백엔드가 떠 있어야 한다.
// - 백엔드를 AUTH_COOKIE_SECURE=0 으로 띄우면 loginThenMeThenPrivacyNotice 가 통과한다.
// - AUTH_COOKIE_SECURE=1 로 띄우고 TEST_RUNNER_SPIKE_EXPECT_SECURE=1 을 주면
//   secureCookieIsNotStoredOverHTTP 도 돈다(그때 loginThenMeThenPrivacyNotice 는 실패해야 맞다).

private let environment = ProcessInfo.processInfo.environment

@Suite(.serialized)
struct SessionCookieSpikeTests {
    let baseURL = URL(string: environment["SPIKE_BASE_URL"] ?? "http://127.0.0.1:8002")!
    let account = SignupBody(username: "spike_ios_cookie", nickname: "spike_ios_nick", password: "spike-ios-pass-1")
    var api: SpikeAPI { SpikeAPI(baseURL: baseURL) }

    /// 공유 쿠키 저장소는 디스크에 남는다. 앞 실행의 쿠키가 섞이지 않게 시험마다 비운다.
    init() async throws {
        clearCookies()
        let signup = try await api.signup(account)
        #expect([201, 409].contains(signup.status), "가입은 처음이면 201, 이미 있으면 409")
        clearCookies()
    }

    @Test func loginThenMeThenPrivacyNotice() async throws {
        let login = try await api.login(LoginBody(username: account.username, password: account.password))
        try #require(login.status == 200, "로그인이 200 이어야 뒤의 실패가 연결·ATS 가 아니라 쿠키 때문임을 안다")

        let cookie = storedCookies().first { $0.name == "rel_session" }
        #expect(cookie != nil, "rel_session 쿠키가 저장돼야 한다")
        if let cookie {
            #expect(!cookie.isSecure)
            #expect(cookie.isHTTPOnly)
            #expect(!cookie.isSessionOnly, "Max-Age 가 있으니 세션 전용 쿠키가 아니다")
        }

        let me = try await api.me()
        try #require(me.status == 200, "GET /auth/me 에 쿠키가 실려야 한다")
        let user = try JSONDecoder().decode(Me.self, from: me.body)
        #expect(user.username == account.username)
        #expect(user.nickname == account.nickname)

        let notice = try await api.acceptPrivacyNotice()
        #expect(notice.status == 204, "Origin 헤더가 없으니 bad_origin(403) 에 걸리지 않아야 한다")
    }

    @Test(.enabled(if: environment["SPIKE_EXPECT_SECURE"] == "1"))
    func secureCookieIsNotStoredOverHTTP() async throws {
        let login = try await api.login(LoginBody(username: account.username, password: account.password))
        try #require(login.status == 200)

        let setCookie = try #require(login.setCookie)
        #expect(setCookie.contains("__Host-rel_session="))
        #expect(setCookie.localizedCaseInsensitiveContains("secure"))
        #expect(storedCookies().isEmpty, "http 로 받은 Secure 쿠키는 저장되지 않는다")

        let me = try await api.me()
        #expect(me.status == 401)
        #expect(String(decoding: me.body, as: UTF8.self).contains("unauthenticated"))
    }

    /// `cookies(for:)` 는 http 주소에 Secure 쿠키를 돌려주지 않는다. 저장 여부를 보려면 전체에서 호스트로 거른다.
    private func storedCookies() -> [HTTPCookie] {
        (HTTPCookieStorage.shared.cookies ?? []).filter { $0.domain == baseURL.host() }
    }

    private func clearCookies() {
        storedCookies().forEach(HTTPCookieStorage.shared.deleteCookie)
    }
}
