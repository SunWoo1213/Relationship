package com.relmemo.app.data

import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

// A1 스파이크용 최소판. 응답 모델·오류 타입·suspend 함수는 A2 에서 만든다.
class ApiClient(private val baseUrl: HttpUrl, cookieJar: CookieJar = MemoryCookieJar()) {
    private val http = OkHttpClient.Builder().cookieJar(cookieJar).build()

    fun signup(username: String, password: String, nickname: String): HttpResult = post(
        "auth/signup",
        JSONObject()
            .put("username", username)
            .put("password", password)
            .put("nickname", nickname)
            .put("privacy_notice_accepted", true)
            .toBody(),
    )

    fun login(username: String, password: String): HttpResult = post(
        "auth/login",
        JSONObject().put("username", username).put("password", password).toBody(),
    )

    fun me(): HttpResult = send(Request.Builder().url(baseUrl.resolve("auth/me")!!).get().build())

    fun acceptPrivacyNotice(): HttpResult = post("auth/privacy-notice", ByteArray(0).toRequestBody())

    private fun post(path: String, body: RequestBody): HttpResult =
        send(Request.Builder().url(baseUrl.resolve(path)!!).post(body).build())

    private fun send(request: Request): HttpResult = http.newCall(request).execute().use { response ->
        HttpResult(
            status = response.code,
            body = response.body.string(),
            setCookieNames = response.headers("Set-Cookie").map { it.substringBefore('=') },
        )
    }

    private fun JSONObject.toBody(): RequestBody = toString().toRequestBody("application/json".toMediaType())
}

data class HttpResult(val status: Int, val body: String, val setCookieNames: List<String>)
