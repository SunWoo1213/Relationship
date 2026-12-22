import Foundation

// I1 스파이크 전용. 쿠키 로그인이 iOS 에서 되는지만 본다. I2 에서 ApiClient 로 바뀐다.

/// `POST /auth/signup`·`POST /auth/login`·`GET /auth/me` 응답(`app/api/schemas.py` 의 `MeOut`).
struct Me: Decodable, Equatable {
    let id: String
    let username: String
    let nickname: String
    let noticeRequired: Bool

    enum CodingKeys: String, CodingKey {
        case id, username, nickname
        case noticeRequired = "notice_required"
    }
}

struct LoginBody: Encodable {
    let username: String
    let password: String
}

struct SignupBody: Encodable {
    let username: String
    let nickname: String
    let password: String
    let privacyNoticeAccepted = true

    enum CodingKeys: String, CodingKey {
        case username, nickname, password
        case privacyNoticeAccepted = "privacy_notice_accepted"
    }
}

/// 상태 코드와 본문을 그대로 돌려준다. 401 같은 실패도 시험이 직접 보게 하려고 던지지 않는다.
struct HTTPReply {
    let status: Int
    let body: Data
    let setCookie: String?
}

/// `URLSession.shared` 를 쓴다. 쿠키는 시스템 저장소(`HTTPCookieStorage.shared`)가 받고 다시 싣는다.
struct SpikeAPI {
    let baseURL: URL

    func signup(_ body: SignupBody) async throws -> HTTPReply {
        try await send("POST", "auth/signup", json: JSONEncoder().encode(body))
    }

    func login(_ body: LoginBody) async throws -> HTTPReply {
        try await send("POST", "auth/login", json: JSONEncoder().encode(body))
    }

    func me() async throws -> HTTPReply {
        try await send("GET", "auth/me")
    }

    func acceptPrivacyNotice() async throws -> HTTPReply {
        try await send("POST", "auth/privacy-notice")
    }

    private func send(_ method: String, _ path: String, json: Data? = nil) async throws -> HTTPReply {
        var request = URLRequest(url: baseURL.appending(path: path))
        request.httpMethod = method
        if let json {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = json
        }
        let (data, response) = try await URLSession.shared.data(for: request)
        let http = response as! HTTPURLResponse
        return HTTPReply(status: http.statusCode, body: data, setCookie: http.value(forHTTPHeaderField: "Set-Cookie"))
    }
}
