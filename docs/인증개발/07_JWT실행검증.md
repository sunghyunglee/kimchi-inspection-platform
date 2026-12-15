# 07. JWT 실행 검증

| 항목 | 내용 |
|---|---|
| 용도 | 로그인 · 토큰 · 권한 검증을 같은 순서로 다시 돌려 결과가 이 표와 같은지 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 실행 환경

| 항목 | 내용 |
|---|---|
| 코드 | 저장소 main `b902256` 새로 클론 |
| 서버 | `python manage.py runserver 127.0.0.1:8078` |
| DB | SQLite `db.sqlite3` (새로 `migrate`) |
| 설정 | `.env.example` 복사, `SECRET_KEY`만 바꿈 |
| 계정 | `admin1` 최고관리자 (role ADMIN, `createsuperuser`), `worker1` · `worker2` 작업자 (API-01 가입 → 승인). 4장 · 화면 URL 실행: `admin2` 관리자 (role ADMIN, `is_superuser` FALSE) 추가 |
| 브라우저 | Playwright Chromium, 화면 1280×800 |
| 실행 시각 | 2026-12-15 11:00:30 (AUTH-V13 토큰 발급) ~ 11:00:38 (화면 검증 끝), 4장 · 화면 URL 10:59:51 ~ 11:00:21 (새 클론), 한국시간 |
| 표의 값 | 비밀번호는 검증용 값, 토큰은 `eyJ…`로 줄임, `logged_in` = `last_login is not null` (TBL-01-C10) |
| 표의 id | 계정 id는 이 검증 DB 값. 사용자 PC에서는 API-18 응답 `id`로 확인 (7장) |
| 결과 | API 검증 33건 · 화면 검증 29건, 기대와 다른 건 0건. 역할별 접근 72칸 |

## 2. 검증 데이터 준비

| 명령 | 결과 |
|---|---|
| .env (.env.example 복사) | SECRET_KEY만 바꿈 |
| `python manage.py migrate` | Applying sessions.0001_initial... OK (마이그레이션 전부 적용) |
| `python manage.py createsuperuser --noinput` | Superuser created successfully. |
| `python manage.py shell` | SIMPLE_JWT 실제 적용 값 읽기 |
| `python manage.py shell` | `worker1`, `worker2` `is_active` = TRUE (Django 관리자 화면 승인 대신) |
| `python manage.py shell` | `worker1`의 만료된 access · refresh 만들기 (`set_exp(lifetime=-1분)`, 설정은 바꾸지 않음) |
| `python manage.py shell` | `worker2` `is_active` = FALSE (Django 관리자 화면 사용 중지 대신) |

### SIMPLE_JWT 실제 적용 값 (`api_settings`)

| 설정 | 값 |
|---|---|
| `ACCESS_TOKEN_LIFETIME` | `0:30:00` |
| `REFRESH_TOKEN_LIFETIME` | `12:00:00` |
| `ROTATE_REFRESH_TOKENS` | `False` |
| `BLACKLIST_AFTER_ROTATION` | `False` |
| `UPDATE_LAST_LOGIN` | `True` |
| `ALGORITHM` | `HS256` |
| `AUTH_HEADER_TYPES` | `('Bearer',)` |
| `AUTH_HEADER_NAME` | `HTTP_AUTHORIZATION` |
| `USER_ID_FIELD` | `id` |
| `USER_ID_CLAIM` | `user_id` |
| `TOKEN_TYPE_CLAIM` | `token_type` |
| `JTI_CLAIM` | `jti` |
| `SIGNING_KEY_IS_SECRET_KEY` | `True` |

### 4장 · 화면 URL 실행 준비 (요청자 4가지)

| 명령 | 결과 |
|---|---|
| .env (.env.example 복사) | SECRET_KEY만 바꿈 |
| `python manage.py migrate` | Applying sessions.0001_initial... OK (마이그레이션 전부 적용) |
| `python manage.py createsuperuser --noinput` | Superuser created successfully. |
| `python manage.py shell` | `admin2` 관리자 생성 (role ADMIN, `is_staff` TRUE, `is_superuser` FALSE, `is_active` TRUE) |
| POST /api/v1/accounts/signup/ (worker1) | 201 |
| `python manage.py shell` | `worker1` `is_active` = TRUE (Django 관리자 화면 승인 대신) |
| POST /api/v1/accounts/token/ (worker1 · admin2 · admin1) | 200 · 200 · 200 |
| 역할별 API 접근 (토큰 없음 · 작업자 · 관리자 · 최고관리자 × API Endpoint 18개) | `{id}` = 999999, POST · PATCH 본문 `{}` |
| 브라우저: 요청자별 토큰으로 /inspection/ · /dashboard/ (관리자), /inspection/history/ · /inspection/reviews/ · /dashboard/devices/ (요청자 4가지) | 화면 URL 접근 |

| 계정 | 성명 | 요청자 | `role` | `is_staff` | `is_superuser` | `is_active` |
|---|---|---|---|---|---|---|
| `admin1` | 관리자1 | 최고관리자 | ADMIN | TRUE | TRUE | TRUE |
| `admin2` | 관리자2 | 관리자 | ADMIN | TRUE | FALSE | TRUE |
| `worker1` | 작업자1 | 작업자 | WORKER | FALSE | FALSE | TRUE |

## 3. 인증 API 검증

| API ID | API 이름 | 기능 ID |
|---|---|---|
| API-01 | 회원가입 | F-001 |
| API-02 | 로그인 (JWT 발급) | F-001 |
| API-13 | 카메라 목록 | F-003 |
| API-13 | 카메라 목록 | F-021 |
| API-17 | 토큰 재발급 | F-001 |
| API-18 | 내 정보 | F-002 |
| API-18 | 내 정보 | F-004 |

| 검증 ID | API ID | 요청자 | 확인 내용 | 요청 | 기대 | 결과 | 응답 | PC 실행 |
|---|---|---|---|---|---|---|---|---|
| AUTH-V01 | API-01 | 토큰 없음 | 가입 (작업자 · 승인 대기로 만들어짐) | `POST /api/v1/accounts/signup/`<br>{"username": "worker1", "full_name": "작업자1", "email": "", "password": "Verify-worker-2026", "password_confirm": "Verify-worker-2026"} | 201 | 201 | {"id": 2, "username": "worker1", "full_name": "작업자1", "email": ""} | - |
| AUTH-V02 | API-01 | 토큰 없음 | 역할 ADMIN을 보내도 작업자로 가입 | `POST /api/v1/accounts/signup/`<br>{"username": "worker2", "full_name": "작업자2", "email": "", "password": "Verify-worker-2026", "password_confirm": "Verify-worker-2026", "role": "ADMIN", "is_staff": true, "is_active": true} | 201 | 201 | {"id": 3, "username": "worker2", "full_name": "작업자2", "email": ""} | - |
| AUTH-V03 | API-01 | 토큰 없음 | 아이디 중복 | `POST /api/v1/accounts/signup/`<br>{"username": "worker1", "full_name": "작업자1", "email": "", "password": "Verify-worker-2026", "password_confirm": "Verify-worker-2026"} | 400 | 400 | {"username": ["이미 사용 중인 아이디입니다."]} | - |
| AUTH-V04 | API-01 | 토큰 없음 | 비밀번호 두 칸 다름 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "작업자3", "email": "", "password": "Verify-worker-2026", "password_confirm": "Verify-other-2026"} | 400 | 400 | {"password_confirm": ["비밀번호가 일치하지 않습니다."]} | - |
| AUTH-V05 | API-01 | 토큰 없음 | 비밀번호 8자 미만 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "작업자3", "email": "", "password": "Ab1!xyz", "password_confirm": "Ab1!xyz"} | 400 | 400 | {"password": ["이 비밀번호는 너무 짧습니다. 최소 8자 이상이어야 합니다."]} | - |
| AUTH-V06 | API-01 | 토큰 없음 | 숫자로만 된 비밀번호 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "작업자3", "email": "", "password": "73920584", "password_confirm": "73920584"} | 400 | 400 | {"password": ["비밀번호가 전부 숫자로 되어 있습니다."]} | - |
| AUTH-V07 | API-01 | 토큰 없음 | 흔한 비밀번호 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "작업자3", "email": "", "password": "password123", "password_confirm": "password123"} | 400 | 400 | {"password": ["너무 흔히 사용되는 비밀번호입니다."]} | - |
| AUTH-V08 | API-01 | 토큰 없음 | 아이디와 비슷한 비밀번호 | `POST /api/v1/accounts/signup/`<br>{"username": "kimchiworker", "full_name": "작업자r", "email": "", "password": "kimchiworker1", "password_confirm": "kimchiworker1"} | 400 | 400 | {"password": ["비밀번호가 아이디와 너무 유사합니다."]} | - |
| AUTH-V09 | API-01 | 토큰 없음 | 성명 빈칸 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "", "email": "", "password": "Verify-worker-2026", "password_confirm": "Verify-worker-2026"} | 400 | 400 | {"full_name": ["이 필드는 blank일 수 없습니다."]} | - |
| AUTH-V10 | API-01 | 토큰 없음 | 이메일 형식 틀림 | `POST /api/v1/accounts/signup/`<br>{"username": "worker3", "full_name": "작업자3", "email": "abc", "password": "Verify-worker-2026", "password_confirm": "Verify-worker-2026"} | 400 | 400 | {"email": ["유효한 이메일 주소를 입력하세요."]} | - |
| AUTH-V11 | API-02 | 토큰 없음 | 승인 대기 계정 (비밀번호 맞음) | `POST /api/v1/accounts/token/`<br>{"username": "worker1", "password": "Verify-worker-2026"} | 401 | 401 | {"detail": "관리자 승인 후 로그인할 수 있습니다."} | - |
| AUTH-V12 | API-02 | 토큰 없음 | 승인 대기 계정 (비밀번호 틀림) | `POST /api/v1/accounts/token/`<br>{"username": "worker1", "password": "Wrong-pass-2026"} | 401 | 401 | {"detail": "아이디 또는 비밀번호가 맞지 않습니다."} | - |
| AUTH-V13 | API-02 | 토큰 없음 | 승인 뒤 로그인 | `POST /api/v1/accounts/token/`<br>{"username": "worker1", "password": "Verify-worker-2026"} | 200 | 200 | {"refresh": "eyJ…", "access": "eyJ…"} | A5 |
| AUTH-V14 | API-02 | 토큰 없음 | 비밀번호 틀림 | `POST /api/v1/accounts/token/`<br>{"username": "worker1", "password": "Wrong-pass-2026"} | 401 | 401 | {"detail": "아이디 또는 비밀번호가 맞지 않습니다."} | - |
| AUTH-V15 | API-02 | 토큰 없음 | 없는 아이디 | `POST /api/v1/accounts/token/`<br>{"username": "nobody", "password": "Verify-worker-2026"} | 401 | 401 | {"detail": "아이디 또는 비밀번호가 맞지 않습니다."} | - |
| AUTH-V16 | API-02 | 토큰 없음 | 비밀번호 빠짐 | `POST /api/v1/accounts/token/`<br>{"username": "worker1"} | 400 | 400 | {"password": ["이 필드는 필수 항목입니다."]} | - |
| AUTH-V17 | API-18 | 작업자 | 내 정보 (작업자) | `GET /api/v1/accounts/me/` | 200 | 200 | {"id": 2, "username": "worker1", "full_name": "작업자1", "email": "", "role": "WORKER"} | A7 |
| AUTH-V18 | API-18 | 최고관리자 | 내 정보 (최고관리자) | `GET /api/v1/accounts/me/` | 200 | 200 | {"id": 1, "username": "admin1", "full_name": "관리자1", "email": "", "role": "ADMIN"} | A7-2 |
| AUTH-V19 | API-18 | 토큰 없음 | 토큰 없음 | `GET /api/v1/accounts/me/` | 401 | 401 | {"detail": "자격 인증 데이터가 제공되지 않았습니다."} | - |
| AUTH-V20 | API-18 | - | 잘못된 토큰 | `GET /api/v1/accounts/me/` | 401 | 401 | {"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": [{"token_class": "AccessToken", "token_type": "access", "message": "Token is invalid"}]} | - |
| AUTH-V21 | API-18 | 작업자 | 만료된 access | `GET /api/v1/accounts/me/` | 401 | 401 | {"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": [{"token_class": "AccessToken", "token_type": "access", "message": "Token is expired"}]} | - |
| AUTH-V22 | API-18 | 작업자 | refresh 토큰으로 요청 | `GET /api/v1/accounts/me/` | 401 | 401 | {"detail": "Given token not valid for any token type", "code": "token_not_valid", "messages": [{"token_class": "AccessToken", "token_type": "access", "message": "Token has wrong type"}]} | - |
| AUTH-V23 | API-17 | 토큰 없음 | 재발급 | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "eyJ…"} | 200 | 200 | {"access": "eyJ…"} | A11 |
| AUTH-V24 | API-17 | 토큰 없음 | 같은 refresh로 다시 재발급 (회전 없음) | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "eyJ…"} | 200 | 200 | {"access": "eyJ…"} | - |
| AUTH-V25 | API-18 | 작업자 | 재발급한 access로 내 정보 | `GET /api/v1/accounts/me/` | 200 | 200 | {"id": 2, "username": "worker1", "full_name": "작업자1", "email": "", "role": "WORKER"} | - |
| AUTH-V26 | API-17 | 토큰 없음 | 만료된 refresh | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "eyJ…"} | 401 | 401 | {"detail": "Token is expired", "code": "token_not_valid"} | - |
| AUTH-V27 | API-17 | 토큰 없음 | 잘못된 refresh | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "abc"} | 401 | 401 | {"detail": "Token is invalid", "code": "token_not_valid"} | - |
| AUTH-V28 | API-17 | 토큰 없음 | access 토큰을 refresh 칸에 | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "eyJ…"} | 401 | 401 | {"detail": "Token has wrong type", "code": "token_not_valid"} | - |
| AUTH-V29 | API-13 | 작업자 | 작업자가 관리자 API | `GET /api/v1/devices/` | 403 | 403 | {"detail": "관리자만 사용할 수 있습니다."} | - |
| AUTH-V30 | API-13 | 최고관리자 | 최고관리자가 관리자 API | `GET /api/v1/devices/` | 200 | 200 | [] | - |
| AUTH-V31 | API-18 | 작업자 | 사용 중지 뒤 남은 access | `GET /api/v1/accounts/me/` | 401 | 401 | {"detail": "User is inactive", "code": "user_inactive"} | - |
| AUTH-V32 | API-17 | 토큰 없음 | 사용 중지 뒤 남은 refresh | `POST /api/v1/accounts/token/refresh/`<br>{"refresh": "eyJ…"} | 401 | 401 | {"detail": "No active account found for the given token."} | - |
| AUTH-V33 | API-02 | 토큰 없음 | 사용 중지 계정 로그인 | `POST /api/v1/accounts/token/`<br>{"username": "worker2", "password": "Verify-worker-2026"} | 401 | 401 | {"detail": "관리자 승인 후 로그인할 수 있습니다."} | - |

#### DB 확인: 가입 직후 (AUTH-V01 · V02 뒤)

```
select id, username, full_name, role, is_staff, is_superuser, is_active, last_login is not null as logged_in
from accounts_user
order by id
```

| id | username | full_name | role | is_staff | is_superuser | is_active | logged_in |
|---|---|---|---|---|---|---|---|
| 1 | admin1 | 관리자1 | ADMIN | TRUE | TRUE | TRUE | FALSE |
| 2 | worker1 | 작업자1 | WORKER | FALSE | FALSE | FALSE | FALSE |
| 3 | worker2 | 작업자2 | WORKER | FALSE | FALSE | FALSE | FALSE |

#### DB 확인: 승인 · 로그인 뒤 (AUTH-V13 뒤)

```
select id, username, full_name, role, is_staff, is_superuser, is_active, last_login is not null as logged_in
from accounts_user
order by id
```

| id | username | full_name | role | is_staff | is_superuser | is_active | logged_in |
|---|---|---|---|---|---|---|---|
| 1 | admin1 | 관리자1 | ADMIN | TRUE | TRUE | TRUE | FALSE |
| 2 | worker1 | 작업자1 | WORKER | FALSE | FALSE | TRUE | TRUE |
| 3 | worker2 | 작업자2 | WORKER | FALSE | FALSE | TRUE | FALSE |

#### DB 확인: `worker2` 사용 중지 뒤 (AUTH-V33 뒤)

```
select id, username, full_name, role, is_staff, is_superuser, is_active, last_login is not null as logged_in
from accounts_user
order by id
```

| id | username | full_name | role | is_staff | is_superuser | is_active | logged_in |
|---|---|---|---|---|---|---|---|
| 1 | admin1 | 관리자1 | ADMIN | TRUE | TRUE | TRUE | TRUE |
| 2 | worker1 | 작업자1 | WORKER | FALSE | FALSE | TRUE | TRUE |
| 3 | worker2 | 작업자2 | WORKER | FALSE | FALSE | FALSE | TRUE |

## 4. 역할별 API 접근

| API ID | Method | Endpoint | 토큰 없음 | 작업자 | 관리자 | 최고관리자 |
|---|---|---|---|---|---|---|
| API-01 | POST | `/api/v1/accounts/signup/` | 400 | 400 | 400 | 400 |
| API-02 | POST | `/api/v1/accounts/token/` | 400 | 400 | 400 | 400 |
| API-03 | POST | `/api/v1/sessions/start/` | 401 | 201 | 201 | 201 |
| API-04 | POST | `/api/v1/sessions/stop/` | 401 | 409 | 409 | 409 |
| API-05 | GET | `/api/v1/inspection/live/` | 401 | 200 | 200 | 200 |
| API-06 | GET | `/api/v1/inspections/` | 401 | 200 | 200 | 200 |
| API-06 | GET | `/api/v1/inspections/{id}/` | 401 | 404 | 404 | 404 |
| API-07 | POST | `/api/v1/reviews/` | 401 | 400 | 400 | 400 |
| API-08 | POST | `/api/v1/inspections/{id}/corrections/` | 401 | 403 | 404 | 404 |
| API-09 | POST | `/api/v1/alerts/{id}/resolve/` | 401 | 403 | 404 | 404 |
| API-13 | GET | `/api/v1/devices/` | 401 | 403 | 200 | 200 |
| API-14 | POST | `/api/v1/devices/` | 401 | 403 | 400 | 400 |
| API-15 | PATCH | `/api/v1/devices/{id}/` | 401 | 403 | 404 | 404 |
| API-16 | GET | `/api/v1/devices/{id}/alerts/` | 401 | 403 | 404 | 404 |
| API-17 | POST | `/api/v1/accounts/token/refresh/` | 400 | 400 | 400 | 400 |
| API-18 | GET | `/api/v1/accounts/me/` | 401 | 200 | 200 | 200 |
| API-19 | GET | `/api/v1/reviews/` | 401 | 200 | 200 | 200 |
| API-20 | GET | `/api/v1/corrections/` | 401 | 403 | 200 | 200 |

| 항목 | 내용 |
|---|---|
| 실행 | 2026-12-15 10:59:51 ~ 10:59:51 한국시간, 새 클론 (2장 4장 · 화면 URL 실행 준비) |
| 요청자 | 토큰 없음, 작업자 `worker1`, 관리자 `admin2`, 최고관리자 `admin1` |
| 요청 | `{id}` = 999999, POST · PATCH 본문 `{}` |
| 판정 | 401 · 403은 권한 단계에서 막힘, 그 밖(200 · 201 · 400 · 404 · 409)은 권한 통과 |
| 대조 | 03. 접근 권한 명세서 3장 기대와 72칸 모두 같음 (빌더 b03 자동 대조) |
| 뒷정리 | 검사 시작 201로 만든 세션은 바로 종료 |

## 5. 화면 검증

| 검증 ID | 화면 · API ID | 요청자 | 확인 내용 | 기대 | 결과 | 화면 그림 |
|---|---|---|---|---|---|---|
| AUTH-V34 | SCR-02 | 토큰 없음 | 토큰 없이 /inspection/ | /accounts/login/ | /accounts/login/ | - |
| AUTH-V35 | SCR-05 | 토큰 없음 | 토큰 없이 /dashboard/ | /accounts/login/ | /accounts/login/ | - |
| AUTH-V36 | SCR-01-2 | 토큰 없음 | 회원가입 화면 | 화면 표시 | 회원가입 · 김치 배추 이물 검사 시스템 | `SCR-01-2_signup.png` |
| AUTH-V37 | SCR-01-2 | 토큰 없음 | 가입 입력 오류 (아이디 중복, 성명 빈칸, 이메일 형식) | 칸마다 서버 문구 | username: 이미 사용 중인 아이디입니다., full_name: 이 필드는 blank일 수 없습니다., email: 유효한 이메일 주소를 입력하세요. | `SCR-01-2_signup_error.png` |
| AUTH-V38 | SCR-01-1 | 토큰 없음 | 가입 성공 → 로그인 화면 안내 | /accounts/login/?signup=done | /accounts/login/?signup=done "가입되었습니다. 관리자 승인 후 로그인할 수 있습니다." | `SCR-01-1_login_signup_done.png` |
| AUTH-V39 | SCR-01-1 | 토큰 없음 | 로그인 화면 | 화면 표시 | 로그인 · 김치 배추 이물 검사 시스템 | `SCR-01-1_login.png` |
| AUTH-V40 | SCR-01-1 | 토큰 없음 | 아이디 · 비밀번호 빈칸으로 로그인 | 요청 없이 안내 | 아이디와 비밀번호를 입력하세요. | - |
| AUTH-V41 | SCR-01-1 | 토큰 없음 | 승인 대기 계정 로그인 | 서버 401 문구 | 관리자 승인 후 로그인할 수 있습니다. | `SCR-01-1_login_pending.png` |
| AUTH-V42 | SCR-01-1 | 토큰 없음 | 비밀번호 틀림 | 서버 401 문구 | 아이디 또는 비밀번호가 맞지 않습니다. | `SCR-01-1_login_error.png` |
| AUTH-V43 | SCR-01-1 | 작업자 | 작업자 로그인 → 역할별 이동 | /inspection/ | /inspection/, 상단 "작업자1 (작업자)", 관리자 메뉴 숨김, localStorage access_token · refresh_token 저장 | `SCR-02_worker_after_login.png` |
| AUTH-V44 | SCR-05 | 작업자 | 작업자가 /dashboard/ | /inspection/ | /inspection/ | - |
| AUTH-V45 | SCR-02 | 작업자 | 로그아웃 | 토큰 2개 삭제, /accounts/login/ | /accounts/login/, access_token 없음, refresh_token 없음 | - |
| AUTH-V46 | SCR-01-1 | 최고관리자 | 최고관리자 로그인 → 역할별 이동 | /dashboard/ | /dashboard/, 상단 "관리자1 (관리자)", 관리자 메뉴 보임 | `SCR-05_admin_after_login.png` |
| AUTH-V47 | SCR-02 | 작업자 | access 만료 · refresh 유효로 /inspection/ | 401 → 재발급 → 같은 요청 200 | GET /api/v1/accounts/me/ 401 → POST /api/v1/accounts/token/refresh/ 200 → GET /api/v1/accounts/me/ 200, access_token 새 값, 상단 "작업자1 (작업자)" | - |
| AUTH-V48 | SCR-02 | 작업자 | access 만료 · refresh 잘못됨으로 /inspection/ | 재발급 실패 → 로그아웃 | GET /api/v1/accounts/me/ 401 → POST /api/v1/accounts/token/refresh/ 401 → /accounts/login/, 토큰 삭제 | - |
| AUTH-V49 | SCR-02 | 관리자 | 관리자 토큰으로 /inspection/ | 열림, 관리자 메뉴 보임 | /inspection/, 상단 "관리자2 (관리자)", 관리자 메뉴 보임 | `SCR-02_admin_inspection.png` |
| AUTH-V50 | SCR-05 | 관리자 | 관리자 토큰으로 /dashboard/ | 열림, 관리자 메뉴 보임 | /dashboard/, 상단 "관리자2 (관리자)", 관리자 메뉴 보임 | `SCR-05_admin_dashboard.png` |
| AUTH-V51 | SCR-03-1 | 토큰 없음 | 토큰 없이 /inspection/history/ | /accounts/login/ 으로 이동 | /accounts/login/ | - |
| AUTH-V52 | SCR-03-1 | 작업자 | 작업자 토큰으로 /inspection/history/ | 열림, 관리자 메뉴 숨김 | /inspection/history/, 상단 "작업자1 (작업자)", 관리자 메뉴 숨김 | `SCR-03_history_worker.png` |
| AUTH-V53 | SCR-03-1 | 관리자 | 관리자 토큰으로 /inspection/history/ | 열림, 관리자 메뉴 보임 | /inspection/history/, 상단 "관리자2 (관리자)", 관리자 메뉴 보임 | `SCR-03_history_admin.png` |
| AUTH-V54 | SCR-03-1 | 최고관리자 | 최고관리자 토큰으로 /inspection/history/ | 열림, 관리자 메뉴 보임 | /inspection/history/, 상단 "관리자1 (관리자)", 관리자 메뉴 보임 | `SCR-03_history_superadmin.png` |
| AUTH-V55 | SCR-04 | 토큰 없음 | 토큰 없이 /inspection/reviews/ | /accounts/login/ 으로 이동 | /accounts/login/ | - |
| AUTH-V56 | SCR-04 | 작업자 | 작업자 토큰으로 /inspection/reviews/ | 열림, 관리자 메뉴 숨김 | /inspection/reviews/, 상단 "작업자1 (작업자)", 관리자 메뉴 숨김 | `SCR-04_reviews_worker.png` |
| AUTH-V57 | SCR-04 | 관리자 | 관리자 토큰으로 /inspection/reviews/ | 열림, 관리자 메뉴 보임 | /inspection/reviews/, 상단 "관리자2 (관리자)", 관리자 메뉴 보임 | `SCR-04_reviews_admin.png` |
| AUTH-V58 | SCR-04 | 최고관리자 | 최고관리자 토큰으로 /inspection/reviews/ | 열림, 관리자 메뉴 보임 | /inspection/reviews/, 상단 "관리자1 (관리자)", 관리자 메뉴 보임 | `SCR-04_reviews_superadmin.png` |
| AUTH-V59 | SCR-06 | 토큰 없음 | 토큰 없이 /dashboard/devices/ | /accounts/login/ 으로 이동 | /accounts/login/ | - |
| AUTH-V60 | SCR-06 | 작업자 | 작업자 토큰으로 /dashboard/devices/ | /inspection/ 으로 이동 | /inspection/ | `SCR-06_devices_worker.png` |
| AUTH-V61 | SCR-06 | 관리자 | 관리자 토큰으로 /dashboard/devices/ | 열림, 관리자 메뉴 보임 | /dashboard/devices/, 상단 "관리자2 (관리자)", 관리자 메뉴 보임 | `SCR-06_devices_admin.png` |
| AUTH-V62 | SCR-06 | 최고관리자 | 최고관리자 토큰으로 /dashboard/devices/ | 열림, 관리자 메뉴 보임 | /dashboard/devices/, 상단 "관리자1 (관리자)", 관리자 메뉴 보임 | `SCR-06_devices_superadmin.png` |

| 작업자 로그인 뒤 /inspection/ (AUTH-V43) | 최고관리자 로그인 뒤 /dashboard/ (AUTH-V46) |
|---|---|
| ![AUTH-V43](./images/SCR-02_worker_after_login.png) | ![AUTH-V46](./images/SCR-05_admin_after_login.png) |

| 관리자 토큰으로 /inspection/ (AUTH-V49) | 관리자 토큰으로 /dashboard/ (AUTH-V50) |
|---|---|
| ![AUTH-V49](./images/SCR-02_admin_inspection.png) | ![AUTH-V50](./images/SCR-05_admin_dashboard.png) |

| 작업자 토큰으로 /inspection/history/ (AUTH-V52) | 관리자 토큰으로 /inspection/history/ (AUTH-V53) |
|---|---|
| ![AUTH-V52](./images/SCR-03_history_worker.png) | ![AUTH-V53](./images/SCR-03_history_admin.png) |

| 작업자 토큰으로 /inspection/reviews/ (AUTH-V56) | 관리자 토큰으로 /inspection/reviews/ (AUTH-V57) |
|---|---|
| ![AUTH-V56](./images/SCR-04_reviews_worker.png) | ![AUTH-V57](./images/SCR-04_reviews_admin.png) |

| 작업자 토큰으로 /dashboard/devices/ (AUTH-V60) | 관리자 토큰으로 /dashboard/devices/ (AUTH-V61) |
|---|---|
| ![AUTH-V60](./images/SCR-06_devices_worker.png) | ![AUTH-V61](./images/SCR-06_devices_admin.png) |

## 6. 테스트

| 항목 | 내용 |
|---|---|
| 명령 | `python manage.py test` (api개발 04와 같은 커밋 · 같은 실행 결과) |
| 결과 | Ran 257 tests, OK |

| 구분 | 테스트 | 결과 |
|---|---|---|
| accounts | `UserRoleStaffConstraintTest.test_create_superuser_is_admin_and_staff` | ok |
| accounts | `UserRoleStaffConstraintTest.test_worker_with_staff_rejected` | ok |
| accounts | `UserRoleStaffConstraintTest.test_admin_without_staff_rejected` | ok |
| accounts | `UserFieldLabelTest.test_inherited_fields_use_table_spec_labels` | ok |
| accounts | `SignupAPITest.test_signup_creates_pending_worker` | ok |
| accounts | `SignupAPITest.test_password_mismatch_rejected` | ok |
| accounts | `SignupAPITest.test_weak_password_rejected` | ok |
| accounts | `SignupAPITest.test_full_name_required` | ok |
| accounts | `SignupAPITest.test_duplicate_username_rejected` | ok |
| accounts | `LoginAPITest.test_login_returns_tokens` | ok |
| accounts | `LoginAPITest.test_wrong_password_rejected` | ok |
| accounts | `LoginAPITest.test_pending_account_rejected` | ok |
| accounts | `LoginAPITest.test_pending_account_with_wrong_password_hides_status` | ok |
| accounts | `LoginAPITest.test_login_updates_last_login` | ok |
| accounts | `LoginAPITest.test_refresh_returns_new_access` | ok |
| accounts | `MeAPITest.test_me_returns_role` | ok |
| accounts | `MeAPITest.test_me_without_token_rejected` | ok |
| accounts | `UserAdminPermissionTest.test_superuser_can_edit_privilege_fields` | ok |
| accounts | `UserAdminPermissionTest.test_manager_cannot_edit_privilege_fields` | ok |
| accounts | `UserAdminPermissionTest.test_manager_can_change_worker_only` | ok |
| accounts | `UserAdminPermissionTest.test_manager_approves_worker_in_admin` | ok |
| accounts | `AuthPageTest.test_login_page` | ok |
| accounts | `AuthPageTest.test_signup_page` | ok |
| 권한 (다른 앱) | `PageShellTest.test_inspection_page` | ok |
| 권한 (다른 앱) | `PageShellTest.test_history_page` | ok |
| 권한 (다른 앱) | `PageShellTest.test_review_page` | ok |
| 권한 (다른 앱) | `PageShellTest.test_dashboard_page` | ok |
| 권한 (다른 앱) | `DevicePageTest.test_device_page` | ok |
| 권한 (다른 앱) | `DeviceAPITest.test_without_token_rejected` | ok |
| 권한 (다른 앱) | `DeviceAPITest.test_worker_forbidden` | ok |
| 권한 (다른 앱) | `CorrectionAPITest.test_admin_only` | ok |
| 권한 (다른 앱) | `CorrectionListAPITest.test_admin_only` | ok |
| 권한 (다른 앱) | `AlertResolveAPITest.test_worker_forbidden_and_anonymous_unauthorized` | ok |

## 7. 사용자 PC 실행 (Insomnia)

업무 API · AI 추론 흐름은 api개발 04 5장. 이 장은 로그인 · 토큰 · 내 정보 줄.

### 7.1 실행 환경

| 항목 | 내용 |
|---|---|
| 도구 | Insomnia 13.5.0 (Windows) |
| 서버 | WSL `python manage.py runserver`, `http://127.0.0.1:8000` (02 「1. 공통」 서버 주소) |
| 코드 | main `b902256` |
| DB | 사용자 PC `backend/db.sqlite3` (실행 전 백업) |
| 계정 | 관리자 `shl`, 작업자 `worker2` (비밀번호 · 토큰은 기록하지 않음) |
| Auth | Bearer Token (Insomnia Auth 탭), 토큰은 API-02 응답 `access` |
| 실행 시각 | 2026-12-15 14:1x ~ 16:27 (한국시간) |

### 7.2 실행 결과

순서 = Insomnia 요청 이름 앞 번호. 3장 줄 「PC 실행」 칸은 첫 순서. 로그인 응답 화면은 토큰이 보여 그림을 넣지 않음.

| 순서 | 검증 ID | API ID | 요청자 | 요청 | 기대 | 실제 | 응답 요지 | 캡처 | 차이 |
|---|---|---|---|---|---|---|---|---|---|
| A5 | AUTH-V13 | API-02 | 토큰 없음 | `POST /api/v1/accounts/token/` 관리자 `shl` 아이디 · 비밀번호 | 200 | 200 | `refresh` · `access` (489 B) | - | - |
| A6 | AUTH-V13 | API-02 | 토큰 없음 | `POST /api/v1/accounts/token/` 작업자 `worker2` 아이디 · 비밀번호 | 200 | 200 | `refresh` · `access` (489 B) | - | 작업자 계정으로 |
| A7 | AUTH-V17 | API-18 | 작업자 | `GET /api/v1/accounts/me/` | 200 | 200 | `id` 4, `username` worker2, `role` WORKER | `A7_AUTH-V17.png` | - |
| A7-2 | AUTH-V18 | API-18 | 관리자 | `GET /api/v1/accounts/me/` | 200 | 200 | `id` 1, `username` shl, `role` ADMIN | `A7-2_AUTH-V18.png` | - |
| A11 | AUTH-V23 | API-17 | 토큰 없음 | `POST /api/v1/accounts/token/refresh/` `{"refresh": "eyJ…"}` | 200 | 200 | `access` 하나만 (244 B, refresh 회전 없음) | - | - |

### 7.3 계획 밖 참고 (토큰 · 인증 줄)

| 요청 | 결과 | 검증 ID |
|---|---|---|
| Basic 인증 (Auth 탭 Basic) | 401 | API-06-V12 |
| Token 칸에 따옴표까지 붙임 | 401 `token_not_valid` | AUTH-V20 |
| refresh 칸에 자리 글자 그대로 | 401 `token_not_valid` | AUTH-V27 |
| 30분 지난 access로 요청 (2번) | 401 "Token is expired" | AUTH-V21 |

### 7.4 증빙 그림

Auth 탭 Token 칸은 점으로 가려짐.

![A7 AUTH-V17](./images/insomnia/A7_AUTH-V17.png)

A7 · AUTH-V17 · API-18 · 작업자 · 200

![A7-2 AUTH-V18](./images/insomnia/A7-2_AUTH-V18.png)

A7-2 · AUTH-V18 · API-18 · 관리자 · 200
