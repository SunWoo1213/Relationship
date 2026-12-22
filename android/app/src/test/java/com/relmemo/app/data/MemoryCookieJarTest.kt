package com.relmemo.app.data

import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

class MemoryCookieJarTest {
    private val server = MockWebServer()
    private val client = OkHttpClient.Builder().cookieJar(MemoryCookieJar()).build()

    @Before
    fun start() = server.start()

    @After
    fun stop() = server.close()

    @Test
    fun `(0a) 받은 쿠키를 다음 요청에 싣는다`() {
        server.enqueue(MockResponse.Builder().addHeader("Set-Cookie", "s=1").build())
        server.enqueue(MockResponse.Builder().build())

        get()
        get()

        server.takeRequest()
        assertEquals("s=1", server.takeRequest().headers["Cookie"])
    }

    @Test
    fun `(0b) Secure 쿠키는 http 요청에 싣지 않는다`() {
        server.enqueue(MockResponse.Builder().addHeader("Set-Cookie", "s=1; Secure").build())
        server.enqueue(MockResponse.Builder().build())

        get()
        get()

        server.takeRequest()
        assertNull(server.takeRequest().headers["Cookie"])
    }

    private fun get() {
        client.newCall(Request.Builder().url(server.url("/")).build()).execute().close()
    }
}
