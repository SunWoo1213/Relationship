# Relationship Android 앱 (Kotlin · Jetpack Compose)

지금은 A1 스파이크까지만 있다. 빈 화면 하나와, 기존 백엔드의 쿠키 로그인이 에뮬레이터에서 되는지 보는 시험이다.

## 준비

```bash
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
cd android
```

## JVM 시험 (에뮬레이터 없이)

```bash
./gradlew :app:testDebugUnitTest
```

`MemoryCookieJarTest` 두 개. (0a) 받은 쿠키를 다음 요청에 싣는다. (0b) Secure 쿠키는 http 요청에 싣지 않는다.

## 계측 시험 (에뮬레이터 + 로컬 백엔드)

에뮬레이터는 Mac 의 `127.0.0.1` 을 `10.0.2.2` 로 부른다. 시험은 `http://10.0.2.2:8001/` 을 부른다.
다른 주소면 `-Pandroid.testInstrumentationRunnerArguments.backendUrl=http://10.0.2.2:<포트>/` 를 붙인다.
시험 계정 `spike_android_a` 는 시험이 스스로 가입한다(이미 있으면 409 로 넘어간다).

```bash
emulator -avd relmemo_api36 -no-window -no-audio -no-snapshot &

# 1) 백엔드를 AUTH_COOKIE_SECURE=1 로 띄운 뒤
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.class=com.relmemo.app.data.SecureBackendCookieTest

# 2) 백엔드를 AUTH_COOKIE_SECURE=0 으로 다시 띄운 뒤
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.class=com.relmemo.app.data.InsecureBackendCookieTest
```

백엔드 띄우기(저장소 루트에서, `.env` 를 셸에 불러온다):

```bash
set -a; . ./.env; set +a
AUTH_COOKIE_SECURE=0 BRIEFING_SCHEDULER_ENABLED= .venv/bin/python -m uvicorn app.main:app --port 8001
```

## 평문 http

`src/debug/res/xml/network_security_config.xml` 만 `10.0.2.2` 에 http 를 연다. `src/main` 의 같은 이름 파일은 막는다.
