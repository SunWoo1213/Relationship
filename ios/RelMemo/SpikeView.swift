import SwiftUI

/// I1 스파이크 화면. 로그인한 뒤 `GET /auth/me` 의 닉네임을 보인다.
/// 실행 인자 `-spikeUsername <아이디> -spikePassword <비밀번호>` 를 주면 칸을 채우고 바로 로그인한다.
struct SpikeView: View {
    @State private var username = UserDefaults.standard.string(forKey: "spikeUsername") ?? ""
    @State private var password = UserDefaults.standard.string(forKey: "spikePassword") ?? ""
    @State private var result = "로그인 전"

    private let api = SpikeAPI(baseURL: URL(string: "http://127.0.0.1:8002")!)

    var body: some View {
        Form {
            TextField("아이디", text: $username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            SecureField("비밀번호", text: $password)
            Button("로그인", action: { Task { await logIn() } })
            Text(result)
        }
        .task {
            if !username.isEmpty && !password.isEmpty { await logIn() }
        }
    }

    private func logIn() async {
        do {
            let login = try await api.login(LoginBody(username: username, password: password))
            guard login.status == 200 else { result = "로그인 \(login.status)"; return }
            let me = try await api.me()
            guard me.status == 200 else { result = "me \(me.status)"; return }
            let user = try JSONDecoder().decode(Me.self, from: me.body)
            result = "\(user.nickname) 님, 로그인됨"
        } catch {
            result = "연결 실패: \(error.localizedDescription)"
        }
    }
}
