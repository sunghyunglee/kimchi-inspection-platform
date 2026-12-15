# 02. 인증 API 명세서

| 항목 | 내용 |
|---|---|
| 용도 | 이 문서만 보고 Insomnia에서 가입 · 로그인 · 토큰 재발급 · 내 정보를 실행하고, 받은 토큰을 다른 API에 넣는 순서를 따른다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 공통

| 항목 | 내용 |
|---|---|
| 서버 주소 | `http://127.0.0.1:8000` (PC에서 `python manage.py runserver`). 07 실행 검증의 8078은 검증 실행용 포트 |
| 대상 | API-01 · 02 · 17 · 18 (업무 API는 api개발 02. API 상세 명세서) |
| 연결 | 칸 → 컬럼: `컬럼 ID` = db설계 07-1 테이블 명세서, `테이블.컬럼` = 물리명 |
| 요청 본문 | JSON (`Content-Type: application/json`) |
| 토큰 | JWT HS256. access 30분, refresh 12시간 (설정은 05. JWT 개발규약) |
| 인증 헤더 | `Authorization: Bearer <access 토큰>` (API-18과 업무 API) |
| Auth 방식 | Bearer Token만 받음 (settings 인증 클래스 `JWTAuthentication` 하나). Basic은 401 (api개발 02 · API-06-V12) |
| 입력 오류 본문 | `{"JSON 칸": ["문구"]}` |
| 인증 오류 본문 | `{"detail": "문구"}`, 토큰 오류는 `"code": "token_not_valid"` 함께 |

### 토큰 내용 (AUTH-V13 응답 토큰)

| claim | access | refresh | 내용 |
|---|---|---|---|
| `token_type` | `access` | `refresh` | 토큰 종류 |
| `exp` | `iat` + 1800 | `iat` + 43200 | 만료 시각 (초) |
| `iat` | 발급 시각 | 발급 시각 | 발급 시각 (초) |
| `jti` | 토큰마다 다름 | 토큰마다 다름 | 토큰 ID |
| `user_id` | `"2"` | `"2"` | TBL-01-C01 (문자열) |

### 토큰 쓰는 순서

| 순서 | 할 일 | API ID | 내용 |
|---|---|---|---|
| 1 | 로그인 | API-02 | `POST http://127.0.0.1:8000/api/v1/accounts/token/`, 응답 `access` · `refresh` 복사 |
| 2 | 토큰 넣기 | - | Insomnia Auth 탭 = Bearer Token, Token 칸 = 1의 `access` |
| 3 | 역할 확인 | API-18 | `GET http://127.0.0.1:8000/api/v1/accounts/me/`, 응답 `role` (WORKER · ADMIN) |
| 4 | 업무 API | - | api개발 02 「처음 실행하는 순서」 5부터 |
| 5 | 30분 뒤 401 | API-17 | 만료된 access는 401 (AUTH-V21). 1의 `refresh`로 새 `access`를 받아 2를 다시 |
| 6 | 12시간 뒤 | API-02 | refresh도 만료되면 (AUTH-V26) 1부터 다시 |

## 2. API 상세

### API-01 `POST /api/v1/accounts/signup/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 작업자 계정을 승인 대기로 만든다. 관리자가 승인해야 로그인할 수 있다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/accounts/signup/` |
| 요청자 | 토큰 없이 누구나 (인증개발 03 3장) |
| Auth | 없음 (Insomnia Auth 탭 = No Auth. Basic 아님) |
| 먼저 필요한 것 | 없음 (아이디 중복 · 비밀번호 규칙만 지킴) |
| 정상 응답 | 201 |
| API 이름 | 회원가입 |
| View · 함수 | `SignupAPIView.post()` |
| 부모 클래스 | `generics.CreateAPIView` |
| 요청 Serializer | `SignupSerializer` |
| 응답 Serializer | `SignupSerializer` |
| 인증 · 권한 | `AllowAny` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `username` | 본문 | 문자열 | 필수 | 최대 150자, 빈칸 불가 | TBL-01-C02 | `accounts_user.username` |
| `full_name` | 본문 | 문자열 | 필수 | 최대 50자, 빈칸 불가 | TBL-01-C04 | `accounts_user.full_name` |
| `email` | 본문 | 문자열 | 선택 | 최대 254자, 빈칸 허용 | TBL-01-C05 | `accounts_user.email` |
| `password` | 본문 | 문자열 | 필수 | 빈칸 불가 | TBL-01-C03 | `accounts_user.password` |
| `password_confirm` | 본문 | 문자열 | 필수 | 빈칸 불가 | - | - |

#### 응답

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-01-C01 | `accounts_user.id` | ID |
| `username` | 문자열 | - | TBL-01-C02 | `accounts_user.username` | 아이디 |
| `full_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `email` | 문자열 | - | TBL-01-C05 | `accounts_user.email` | 이메일 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 201 | 가입. 작업자 · 승인 대기로 저장 | 응답 표 | AUTH-V01 |
| 201 | `role` 등 다른 칸은 무시 (`role`: ADMIN을 보내도 WORKER) | 응답 표 | AUTH-V02 |
| 400 | 아이디 중복 | `{"username": ["이미 사용 중인 아이디입니다."]}` | AUTH-V03 |
| 400 | 비밀번호 두 칸 다름 | `{"password_confirm": ["비밀번호가 일치하지 않습니다."]}` | AUTH-V04 |
| 400 | 비밀번호 8자 미만 | `{"password": ["이 비밀번호는 너무 짧습니다. 최소 8자 이상이어야 합니다."]}` | AUTH-V05 |
| 400 | 숫자로만 된 비밀번호 | `{"password": ["비밀번호가 전부 숫자로 되어 있습니다."]}` | AUTH-V06 |
| 400 | 흔한 비밀번호 | `{"password": ["너무 흔히 사용되는 비밀번호입니다."]}` | AUTH-V07 |
| 400 | 아이디와 비슷한 비밀번호 | `{"password": ["비밀번호가 아이디와 너무 유사합니다."]}` | AUTH-V08 |
| 400 | 성명 빈칸 | `{"full_name": ["이 필드는 blank일 수 없습니다."]}` | AUTH-V09 |
| 400 | 이메일 형식 틀림 | `{"email": ["유효한 이메일 주소를 입력하세요."]}` | AUTH-V10 |

다른 줄의 요청 모양은 07 3장 같은 검증 ID.

#### JSON 예시 (AUTH-V01)

요청 `POST http://127.0.0.1:8000/api/v1/accounts/signup/`

```json
{
  "username": "worker1",
  "full_name": "작업자1",
  "email": "",
  "password": "Verify-worker-2026",
  "password_confirm": "Verify-worker-2026"
}
```

응답 201

```json
{
  "id": 2,
  "username": "worker1",
  "full_name": "작업자1",
  "email": ""
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-001 | 회원가입·로그인 |
| 화면 요소 | SCR-01-2-E06 | 가입하기 버튼 |
| 테이블 | TBL-01 | `accounts_user` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-01-S03 | View | `CreateAPIView.post()` (`SignupAPIView`가 물려받음) | 본문 검증 → 저장 → 201 | 요청 전체, 응답 전체 |
| API-01-S04 | Serializer | `SignupSerializer.validate()` | 비밀번호 두 칸 일치 · 비밀번호 규칙 검사(아이디 · 성명과 비슷하면 400), 아이디 중복은 모델 UNIQUE로 400 | `username`, `full_name`, `password`, `password_confirm` |
| API-01-S05 | Serializer | `SignupSerializer.create()` | `password_confirm`을 빼고 승인 대기 계정으로 만듦 | `username`, `full_name`, `email`, `password` |
| API-01-S06 | Model | `User` | 1행 INSERT (역할 WORKER, 승인 대기, 비밀번호는 해시로) | `id` |

전체 단계 = api개발 03 API-01 `POST /api/v1/accounts/signup/` (API-01-S01 ~ S06)

### API-02 `POST /api/v1/accounts/token/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 승인된 계정의 아이디 · 비밀번호로 access · refresh 토큰을 받는다. `accounts_user.last_login`이 갱신된다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/accounts/token/` |
| 요청자 | 토큰 없이 누구나 (인증개발 03 3장) |
| Auth | 없음 (Insomnia Auth 탭 = No Auth. Basic 아님) |
| 먼저 필요한 것 | 승인된 계정 = API-01 가입 뒤 관리자 승인 (Django 관리자 화면, 인증개발 03 5장) |
| 정상 응답 | 200 |
| API 이름 | 로그인 (JWT 발급) |
| View · 함수 | `LoginAPIView.post()` |
| 부모 클래스 | `TokenObtainPairView` |
| 요청 Serializer | `LoginSerializer` |
| 응답 Serializer | - |
| 인증 · 권한 | 없음 (`TokenViewBase`) |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `username` | 본문 | 문자열 | 필수 | 빈칸 불가 | TBL-01-C02 | `accounts_user.username` |
| `password` | 본문 | 문자열 | 필수 | 빈칸 불가 | TBL-01-C03 | `accounts_user.password` |

#### 응답

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `refresh` | 문자열 | - | - | - | refresh 토큰 (JWT, 12시간) |
| `access` | 문자열 | - | - | - | access 토큰 (JWT, 30분) |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 로그인. `last_login` 갱신 | 응답 표 | AUTH-V13 |
| 401 | 승인 대기 계정, 비밀번호 맞음 | `{"detail": "관리자 승인 후 로그인할 수 있습니다."}` | AUTH-V11 |
| 401 | 승인 대기 계정, 비밀번호 틀림 (상태를 알려 주지 않음) | `{"detail": "아이디 또는 비밀번호가 맞지 않습니다."}` | AUTH-V12 |
| 401 | 비밀번호 틀림 | `{"detail": "아이디 또는 비밀번호가 맞지 않습니다."}` | AUTH-V14 |
| 401 | 없는 아이디 | `{"detail": "아이디 또는 비밀번호가 맞지 않습니다."}` | AUTH-V15 |
| 401 | 사용 중지 계정, 비밀번호 맞음 | `{"detail": "관리자 승인 후 로그인할 수 있습니다."}` | AUTH-V33 |
| 400 | 비밀번호 빠짐 | `{"password": ["이 필드는 필수 항목입니다."]}` | AUTH-V16 |

다른 줄의 요청 모양은 07 3장 같은 검증 ID.

#### JSON 예시 (AUTH-V13)

요청 `POST http://127.0.0.1:8000/api/v1/accounts/token/`

```json
{
  "username": "worker1",
  "password": "Verify-worker-2026"
}
```

응답 200 (토큰은 `eyJ…`로 줄임)

```json
{
  "refresh": "eyJ…",
  "access": "eyJ…"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-001 | 회원가입·로그인 |
| 화면 요소 | SCR-01-1-E04 | 로그인 버튼 |
| 테이블 | TBL-01 | `accounts_user` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-02-S03 | View | `TokenViewBase.post()` (`LoginAPIView`가 물려받음) | 본문을 `LoginSerializer`로 검증해 토큰 2개를 200으로 | 요청 전체 |
| API-02-S04 | Serializer | `LoginSerializer.validate()` | 부모 검증이 실패하면 비밀번호가 맞는 승인 대기 계정만 401 `pending_account`, 나머지 401 `no_active_account` | `username`, `password` |
| API-02-S05 | Serializer | `TokenObtainPairSerializer.validate()` | `authenticate()` 뒤 access 30분 · refresh 12시간 발급 | `refresh`, `access` |

전체 단계 = api개발 03 API-02 `POST /api/v1/accounts/token/` (API-02-S01 ~ S06)

### API-17 `POST /api/v1/accounts/token/refresh/`

| 항목 | 내용 |
|---|---|
| 하는 일 | access가 만료(30분)되면 refresh로 새 access를 받는다. refresh는 그대로 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/accounts/token/refresh/` |
| 요청자 | 토큰 없이 누구나 (인증개발 03 3장) |
| Auth | 없음 (Insomnia Auth 탭 = No Auth. Basic 아님) |
| 먼저 필요한 것 | 본문 `refresh` = API-02 응답 `refresh` (12시간 안) |
| 정상 응답 | 200 |
| API 이름 | 토큰 재발급 |
| View · 함수 | `TokenRefreshView.post()` |
| 부모 클래스 | `TokenViewBase` |
| 요청 Serializer | `TokenRefreshSerializer` |
| 응답 Serializer | - |
| 인증 · 권한 | 없음 (`TokenViewBase`) |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `refresh` | 본문 | 문자열 | 필수 | 로그인 때 받은 refresh 토큰 | - | - |

#### 응답

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `access` | 문자열 | - | - | - | access 토큰 (JWT, 30분) |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 재발급 (refresh는 그대로, 새 access만) | 응답 표 | AUTH-V23 |
| 200 | 같은 refresh로 다시 재발급 (회전 없음) | 응답 표 | AUTH-V24 |
| 401 | 만료된 refresh | `{"detail": "Token is expired", "code": "token_not_valid"}` | AUTH-V26 |
| 401 | 잘못된 refresh | `{"detail": "Token is invalid", "code": "token_not_valid"}` | AUTH-V27 |
| 401 | access 토큰을 보냄 | `{"detail": "Token has wrong type", "code": "token_not_valid"}` | AUTH-V28 |
| 401 | 사용 중지 계정의 refresh | `{"detail": "No active account found for the given token."}` | AUTH-V32 |

다른 줄의 요청 모양은 07 3장 같은 검증 ID.

#### JSON 예시 (AUTH-V23)

요청 `POST http://127.0.0.1:8000/api/v1/accounts/token/refresh/`

```json
{
  "refresh": "eyJ…"
}
```

응답 200 (토큰은 `eyJ…`로 줄임)

```json
{
  "access": "eyJ…"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-001 | 회원가입·로그인 |
| 화면 요소 | SCR-01-1-E04 | 로그인 버튼 |
| 테이블 | TBL-01 | `accounts_user` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-17-S03 | View | `TokenViewBase.post()` (`TokenRefreshView`가 물려받음) | 본문을 `TokenRefreshSerializer`로 검증해 새 access를 200으로 | 요청 전체 |
| API-17-S04 | Serializer | `TokenRefreshSerializer.validate()` | refresh 서명 · 만료 · 계정 사용 여부 검사(실패 401) 뒤 새 access 발급, refresh는 그대로 | `refresh`, `access` |

전체 단계 = api개발 03 API-17 `POST /api/v1/accounts/token/refresh/` (API-17-S01 ~ S04)

### API-18 `GET /api/v1/accounts/me/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 로그인한 사용자의 아이디 · 성명 · 이메일 · 역할을 본다. 화면은 `role`로 이동할 곳을 고른다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/accounts/me/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | access 토큰 = API-02 응답 `access` |
| 정상 응답 | 200 |
| API 이름 | 내 정보 |
| View · 함수 | `MeAPIView.get()` |
| 부모 클래스 | `generics.RetrieveAPIView` |
| 요청 Serializer | - |
| 응답 Serializer | `UserSerializer` |
| 인증 · 권한 | `IsAuthenticated` |

#### 요청

본문 없음. 헤더 `Authorization: Bearer <access 토큰>`

#### 응답

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-01-C01 | `accounts_user.id` | ID |
| `username` | 문자열 | - | TBL-01-C02 | `accounts_user.username` | 아이디 |
| `full_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `email` | 문자열 | - | TBL-01-C05 | `accounts_user.email` | 이메일 |
| `role` | 문자열 | - | TBL-01-C06 | `accounts_user.role` | 역할, WORKER · ADMIN |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 작업자 | 응답 표 | AUTH-V17 |
| 200 | 최고관리자 | 응답 표 | AUTH-V18 |
| 200 | 재발급한 access | 응답 표 | AUTH-V25 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | AUTH-V19 |
| 401 | 잘못된 토큰 | `{"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": […]}` | AUTH-V20 |
| 401 | 만료된 access | `{"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": […]}` | AUTH-V21 |
| 401 | refresh 토큰을 보냄 | `{"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": […]}` | AUTH-V22 |
| 401 | 사용 중지 계정의 access | `{"detail": "User is inactive", "code": "user_inactive"}` | AUTH-V31 |

다른 줄의 요청 모양은 07 3장 같은 검증 ID.

#### JSON 예시 (AUTH-V17)

요청 `GET http://127.0.0.1:8000/api/v1/accounts/me/` (헤더 `Authorization: Bearer eyJ…`)

응답 200

```json
{
  "id": 2,
  "username": "worker1",
  "full_name": "작업자1",
  "email": "",
  "role": "WORKER"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-002 | 역할 구분 |
| 기능 | F-004 | AI 모델 등록·표시 |
| 화면 요소 | SCR-01-1-E04 | 로그인 버튼 |
| 화면 요소 | SCR-02-E02 | 상단 정보 |
| 테이블 | TBL-01 | `accounts_user` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-18-S04 | View | `RetrieveAPIView.get()` (`MeAPIView`가 물려받음) | 로그인한 사용자를 직렬화해 200 | 응답 전체 |
| API-18-S06 | Serializer | `UserSerializer` | 비밀번호 없이 5칸 | `id`, `username`, `full_name`, `email`, `role` |

전체 단계 = api개발 03 API-18 `GET /api/v1/accounts/me/` (API-18-S01 ~ S06)

## 3. 로그아웃 (브라우저)

| 항목 | 내용 |
|---|---|
| 서버 API | 없음 (토큰 블랙리스트 `rest_framework_simplejwt.token_blacklist`를 `INSTALLED_APPS`에 넣지 않음) |
| 함수 | `logout()` (`static/js/api.js`) |
| 하는 일 | `localStorage`의 `access_token` · `refresh_token` 삭제 → `/accounts/login/` 이동 |
| 부르는 곳 | 상단 [로그아웃] 버튼 `#logoutButton`, 재발급 실패, 내 정보 조회 실패 |
| 검증 ID | AUTH-V45 |
