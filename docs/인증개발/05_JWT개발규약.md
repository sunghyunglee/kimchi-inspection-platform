# 05. JWT 개발규약

| 항목 | 내용 |
|---|---|
| 용도 | 토큰 시간 · 저장 위치 · 헤더 · 401 · 403 처리 규칙을 보고 코드가 그 규칙대로인지 맞춘다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-001 | 회원가입·로그인 |
| 기능 | F-002 | 역할 구분 |
| 테이블 | TBL-01 | `accounts_user` |

## 1. 토큰 설정 (`SIMPLE_JWT`)

| 항목 | 설정 | 값 | 정한 곳 |
|---|---|---|---|
| access 토큰 유효 시간 | `ACCESS_TOKEN_LIFETIME` | 30분 (`0:30:00`) | `config/settings.py` |
| refresh 토큰 유효 시간 | `REFRESH_TOKEN_LIFETIME` | 12시간 (`12:00:00`) | `config/settings.py` |
| 재발급 때 refresh 새로 발급 | `ROTATE_REFRESH_TOKENS` | False | `config/settings.py` |
| 쓴 refresh 블랙리스트 | `BLACKLIST_AFTER_ROTATION` | False | `config/settings.py` |
| 로그인 때 최종로그인일시 갱신 | `UPDATE_LAST_LOGIN` | True | `config/settings.py` |
| 헤더 종류 | `AUTH_HEADER_TYPES` | `Bearer` (`('Bearer',)`) | `config/settings.py` |
| 헤더 이름 | `AUTH_HEADER_NAME` | `Authorization` (`HTTP_AUTHORIZATION`) | Simple JWT 기본값 |
| 서명 방식 | `ALGORITHM` | HS256 | Simple JWT 기본값 |
| 서명 키 | `SIGNING_KEY` | `SECRET_KEY` (`.env`) | Simple JWT 기본값 |
| 사용자 claim | `USER_ID_CLAIM` | `user_id` = `User.id` | Simple JWT 기본값 |
| 토큰 종류 claim | `TOKEN_TYPE_CLAIM` | `token_type` | Simple JWT 기본값 |
| 토큰 ID claim | `JTI_CLAIM` | `jti` | Simple JWT 기본값 |

| 항목 | 내용 |
|---|---|
| 값 출처 | 실행 서버 `rest_framework_simplejwt.settings.api_settings` (07 2장) |
| 라이브러리 | `djangorestframework-simplejwt` 5.5.1 (`requirements.txt`) |

## 2. 서버 인증 규칙

| 항목 | 규칙 | 코드 |
|---|---|---|
| 인증 클래스 | 모든 API `JWTAuthentication` | `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]` |
| 기본 권한 | 모든 API `IsAuthenticated` | `REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]` |
| 토큰 없이 쓰는 API | API-01 (`AllowAny`), API-02 · API-17 (`TokenViewBase`) | `apps/accounts/views.py`, `rest_framework_simplejwt.views` |
| 관리자 API | `IsAdminRole` 추가 (권한 표는 03. 접근 권한 명세서) | `apps/common/permissions.py` |
| 사용 중지 계정 | 남은 access · refresh 모두 401 (`is_active` 검사) | `JWTAuthentication.get_user`, `TokenRefreshSerializer.validate` |
| 로그아웃 | 서버 처리 없음. 토큰은 만료 시각까지 유효 | 토큰 블랙리스트 앱 없음 |

## 3. 브라우저 저장 · 전송 규칙

| 항목 | 규칙 | 코드 |
|---|---|---|
| 저장 위치 | `localStorage` `access_token`, `refresh_token` | `static/js/api.js` 상수, `login.js` `saveToken()` |
| 저장 시점 | 로그인 200 응답 직후 두 토큰 저장 | `login.js` `submitLogin()` → `saveToken()` |
| API 요청 | 모든 업무 · 내 정보 요청은 `apiFetch()`로. `Authorization: Bearer <access>` 붙임 | `api.js` `apiFetch()`, `withToken()` |
| 본문 형식 | 본문이 있으면 `Content-Type: application/json` | `api.js` `withToken()` |
| 토큰 없이 보내는 요청 | 가입 · 로그인 · 재발급은 `fetch()` 직접 (남은 옛 토큰이 헤더에 붙지 않게) | `signup.js` `submitSignup()`, `login.js` `submitLogin()`, `api.js` `requestNewAccess()` |
| 재발급 | access 만료(401) 때 refresh로 1번, 같은 요청 다시 보냄 | `api.js` `apiFetch()` → `refreshToken()` |
| 동시 재발급 | 여러 요청이 동시에 401이어도 재발급 요청은 1번 | `api.js` `refreshing` |
| 재발급 실패 | `logout()` | `api.js` `apiFetch()` |
| 로그아웃 | 두 토큰 삭제 → `/accounts/login/` | `api.js` `logout()` |
| 화면 역할 확인 | 내 정보(API-18) `role`로 이름 · 메뉴 표시, 다른 역할은 /inspection/ | `api.js` `loadCurrentUser()` |
| 화면 글자 | 서버 문구 · 사용자 값은 `textContent`로만 넣음 | `api.js` `showMessage()` |

### 토큰 JSON 칸 ↔ 브라우저 저장

| API ID | 방향 | JSON 칸 · 헤더 | `localStorage` 키 | 코드 |
|---|---|---|---|---|
| API-02 | 응답 | `access` | `access_token` | `login.js` `saveToken()` |
| API-02 | 응답 | `refresh` | `refresh_token` | `login.js` `saveToken()` |
| API-17 | 요청 | `refresh` | `refresh_token` | `api.js` `requestNewAccess()` |
| API-17 | 응답 | `access` | `access_token` | `api.js` `requestNewAccess()` |
| API-18 | 헤더 | `Authorization: Bearer` | `access_token` | `api.js` `withToken()` |

## 4. 재발급 흐름

| 상황 | 브라우저 | 서버 응답 | 검증 ID |
|---|---|---|---|
| access 유효 | 요청 그대로 | 200 | AUTH-V25 |
| access 만료, refresh 유효 | `apiFetch()` 401 → API-17 → 새 access 저장 → 같은 요청 다시 | 401 → 200 → 200 | AUTH-V47 |
| access 만료, refresh 잘못됨 · 만료 | `apiFetch()` 401 → API-17 401 → `logout()` | 401 → 401 | AUTH-V48 |
| refresh 다시 사용 | 같은 refresh로 몇 번이든 재발급 (회전 없음) | 200 | AUTH-V24 |

## 5. 401 · 403 처리

| 응답 | 서버 조건 | 서버 문구 | 브라우저 처리 | 검증 ID |
|---|---|---|---|---|
| 401 | 토큰 없음 | 자격 인증 데이터가 제공되지 않았습니다. | 재발급 시도 → refresh 없으면 `logout()` | AUTH-V19 |
| 401 | access 만료 | Given token not valid for any token type | 재발급 → 같은 요청 다시 | AUTH-V21 |
| 401 | 잘못된 토큰 · refresh 토큰을 헤더에 | Given token not valid for any token type | 재발급 시도 → 실패하면 `logout()` | AUTH-V20 |
| 401 | 사용 중지 계정 | User is inactive | 재발급 401 → `logout()` | AUTH-V31 |
| 403 | 작업자가 관리자 API | 관리자만 사용할 수 있습니다. | `apiFetch()`는 그대로 돌려줌, 화면이 문구 표시 | AUTH-V29 |
| - | 작업자가 /dashboard/ | - | `loadCurrentUser("ADMIN")` → /inspection/ | AUTH-V44 |

## 6. 지킬 것

| 규칙 | 이유 · 근거 |
|---|---|
| API 호출은 `apiFetch()`만 씀 (가입 · 로그인 · 재발급 제외) | 토큰 헤더 · 재발급 · 로그아웃을 한 곳에서 처리 |
| 권한 판단은 API가 함. 화면의 역할 확인은 이동용 | 화면 URL은 누구나 받음 (03 4장) |
| 토큰 시간 · 회전 설정은 `SIMPLE_JWT`에서만 바꿈 | 이 문서 1장 값, 07 검증과 같이 갱신 |
| 비밀번호 · 토큰 원문을 로그 · 화면에 남기지 않음 | `password`는 `write_only`, 응답에 없음 (02 API-01) |
| `SECRET_KEY`는 `.env`에만 | 서명 키 = `SECRET_KEY` |
