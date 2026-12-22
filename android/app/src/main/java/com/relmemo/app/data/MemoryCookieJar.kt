package com.relmemo.app.data

import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl

class MemoryCookieJar : CookieJar {
    private val stored = mutableListOf<Cookie>()

    @Synchronized
    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        for (cookie in cookies) {
            stored.removeAll { it.name == cookie.name && it.domain == cookie.domain && it.path == cookie.path }
            stored += cookie
        }
    }

    // OkHttp 은 Secure·도메인·경로 검사를 저장소에 맡긴다. matches 를 부르지 않으면 Secure 쿠키가 http 로 나간다.
    @Synchronized
    override fun loadForRequest(url: HttpUrl): List<Cookie> {
        val now = System.currentTimeMillis()
        stored.removeAll { it.expiresAt <= now }
        return stored.filter { it.matches(url) }
    }
}
