package com.relmemo.app.data

import androidx.test.platform.app.InstrumentationRegistry
import okhttp3.CookieJar
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// 에뮬레이터에서 Mac 의 로컬 백엔드(10.0.2.2)를 실제로 부른다.
// 백엔드 설정마다 한 클래스씩 돈다. 실행 명령은 android/README.md 에 있다.
// 메서드 이름에 공백을 쓰지 않는다. minSdk 26 의 DEX 는 이름 속 공백을 받지 않는다(API 30 부터 받는다).

private const val USERNAME = "spike_android_a"
private const val NICKNAME = "spike_android_a"
private const val PASSWORD = "spike-android-local-only"

private fun baseUrl() =
    (InstrumentationRegistry.getArguments().getString("backendUrl") ?: "http://10.0.2.2:8001/").toHttpUrl()

// 가입은 고지 동의를 함께 기록한다. 이미 있으면 409 username_taken 이다.
private fun ensureAccount() {
    val signup = ApiClient(baseUrl(), CookieJar.NO_COOKIES).signup(USERNAME, PASSWORD, NICKNAME)
    assertTrue("signup: ${signup.status} ${signup.body}", signup.status == 201 || signup.status == 409)
}

private fun ApiClient.loginOk(expectedCookie: String) {
    val login = login(USERNAME, PASSWORD)
    assertEquals("login body: ${login.body}", 200, login.status)
    assertEquals("백엔드 설정이 이 시험과 다르다", listOf(expectedCookie), login.setCookieNames)
}

// 백엔드를 AUTH_COOKIE_SECURE=1 로 띄웠을 때.
class SecureBackendCookieTest {
    @Before
    fun setUp() = ensureAccount()

    // (2) Secure 쿠키는 http 에서 실리지 않아 me 가 401 이다
    @Test
    fun secureCookie_isNotSentOverHttp() {
        val api = ApiClient(baseUrl(), MemoryCookieJar())
        api.loginOk("__Host-rel_session")
        assertEquals(401, api.me().status)
    }
}

// 백엔드를 AUTH_COOKIE_SECURE=0 으로 띄웠을 때.
class InsecureBackendCookieTest {
    @Before
    fun setUp() = ensureAccount()

    // (1) 쿠키 저장소가 없으면 me 가 401 이다
    @Test
    fun noCookieJar_meIs401() {
        val api = ApiClient(baseUrl(), CookieJar.NO_COOKIES)
        api.loginOk("rel_session")
        assertEquals(401, api.me().status)
    }

    // (3) 쿠키 저장소가 있으면 me 200 이고 고지 동의 POST 가 204 다
    @Test
    fun cookieJar_meIs200_privacyNoticeIs204() {
        val api = ApiClient(baseUrl(), MemoryCookieJar())
        api.loginOk("rel_session")

        val me = api.me()
        assertEquals(200, me.status)
        assertTrue(me.body, me.body.contains("\"username\":\"$USERNAME\""))

        assertEquals(204, api.acceptPrivacyNotice().status)
        assertTrue(api.me().body.contains("\"notice_required\":false"))
    }
}
