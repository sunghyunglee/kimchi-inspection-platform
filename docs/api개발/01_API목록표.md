# 01. API 목록표

| 항목 | 내용 |
|---|---|
| 용도 | API ID마다 Method · 주소 · View · 요청 · 응답 모양 · 구현 PR을 한 장에서 찾는다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. API 목록

화면 요소 ID 칸의 구현 HTML id는 화면개발 03, 화면이 부르는 때 · 읽는 칸은 화면개발 07.

<table>
<colgroup><col style="width:6%"><col style="width:11%"><col style="width:5%"><col style="width:18%"><col style="width:18%"><col style="width:5%"><col style="width:10%"><col style="width:7%"><col style="width:11%"><col style="width:9%"></colgroup>
<thead><tr><th>API ID</th><th style="min-width:5.5em">API 이름</th><th>Method</th><th>Endpoint</th><th>View · 함수</th><th>기능 ID</th><th>기능명</th><th>화면 ID</th><th>화면 요소 ID</th><th>구현</th></tr></thead>
<tbody>
<tr><td>API-01</td><td>회원가입</td><td>POST</td><td><code>/api/v1/accounts/signup/</code></td><td><code>SignupAPIView.post()</code></td><td>F-001</td><td>회원가입·로그인</td><td>SCR-01-2</td><td>SCR-01-2-E06</td><td>#31 · <code>08a679f</code></td></tr>
<tr><td>API-02</td><td>로그인 (JWT 발급)</td><td>POST</td><td><code>/api/v1/accounts/token/</code></td><td><code>LoginAPIView.post()</code></td><td>F-001</td><td>회원가입·로그인</td><td>SCR-01-1</td><td>SCR-01-1-E04</td><td>#31 · <code>08a679f</code></td></tr>
<tr><td>API-03</td><td>검사 시작</td><td>POST</td><td><code>/api/v1/sessions/start/</code></td><td><code>SessionViewSet.start()</code></td><td>F-005</td><td>검사 시작·종료·종료 보고</td><td>SCR-02</td><td>SCR-02-E05</td><td>#43 · <code>10adbeb</code></td></tr>
<tr><td>API-04</td><td>검사 종료 · 종료 보고</td><td>POST</td><td><code>/api/v1/sessions/stop/</code></td><td><code>SessionViewSet.stop()</code></td><td>F-005</td><td>검사 시작·종료·종료 보고</td><td>SCR-02</td><td>SCR-02-E05</td><td>#43 · <code>10adbeb</code></td></tr>
<tr><td rowspan="15">API-05</td><td rowspan="15">실시간 상태</td><td rowspan="15">GET</td><td rowspan="15"><code>/api/v1/inspection/live/</code></td><td rowspan="15"><code>LiveStateAPIView.get()</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-05</td><td>SCR-05-E02</td><td rowspan="15">#63 · <code>5c6061e</code></td></tr>
<tr><td rowspan="2">F-004</td><td rowspan="2">AI 모델 등록·표시</td><td>SCR-02</td><td>SCR-02-E02</td></tr>
<tr><td>SCR-06</td><td>SCR-06-E06</td></tr>
<tr><td rowspan="2">F-010</td><td rowspan="2">실시간 판정 표시</td><td rowspan="2">SCR-02</td><td>SCR-02-E06</td></tr>
<tr><td>SCR-02-E08</td></tr>
<tr><td>F-011</td><td>UNKNOWN 경보</td><td>SCR-02</td><td>SCR-02-E09</td></tr>
<tr><td rowspan="3">F-012</td><td rowspan="3">검사 공백 감지</td><td rowspan="2">SCR-02</td><td>SCR-02-E03</td></tr>
<tr><td>SCR-02-E09</td></tr>
<tr><td>SCR-05</td><td>SCR-05-E02</td></tr>
<tr><td rowspan="2">F-013</td><td rowspan="2">경보 해소</td><td rowspan="2">SCR-05</td><td>SCR-05-E04</td></tr>
<tr><td>SCR-05-E05</td></tr>
<tr><td rowspan="2">F-018</td><td rowspan="2">오늘 KPI 표시</td><td>SCR-02</td><td>SCR-02-E10</td></tr>
<tr><td>SCR-05</td><td>SCR-05-E03</td></tr>
<tr><td>F-021</td><td>감시 카메라 흐름 판단</td><td>SCR-02</td><td>SCR-02-E04</td></tr>
<tr><td>F-022</td><td>감시 카메라 경보</td><td>SCR-05</td><td>SCR-05-E04</td></tr>
<tr><td rowspan="9">API-06</td><td rowspan="9">검사 이력<br>검사 이력 상세</td><td rowspan="9">GET<br>GET</td><td rowspan="9"><code>/api/v1/inspections/</code><br><code>/api/v1/inspections/{id}/</code></td><td rowspan="9"><code>InspectionViewSet.list()</code><br><code>InspectionViewSet.retrieve()</code></td><td rowspan="3">F-010</td><td rowspan="3">실시간 판정 표시</td><td rowspan="2">SCR-02</td><td>SCR-02-E06</td><td rowspan="9">#53 · <code>a3d732c</code></td></tr>
<tr><td>SCR-02-E07</td></tr>
<tr><td>SCR-03-3</td><td>SCR-03-3-E01</td></tr>
<tr><td>F-014</td><td>육안 재검수 기록</td><td>SCR-04</td><td>SCR-04-E02</td></tr>
<tr><td rowspan="3">F-015</td><td rowspan="3">실패 분리·재시도</td><td rowspan="2">SCR-03-3</td><td>SCR-03-3-E02</td></tr>
<tr><td>SCR-03-3-E03</td></tr>
<tr><td>SCR-05</td><td>SCR-05-E07</td></tr>
<tr><td rowspan="2">F-017</td><td rowspan="2">검사 이력 조회</td><td rowspan="2">SCR-03-1</td><td>SCR-03-1-E02</td></tr>
<tr><td>SCR-03-1-E03</td></tr>
<tr><td>API-07</td><td>육안 재검수 저장</td><td>POST</td><td><code>/api/v1/reviews/</code></td><td><code>ReviewViewSet.create()</code></td><td>F-014</td><td>육안 재검수 기록</td><td>SCR-04</td><td>SCR-04-E07</td><td>#55 · <code>4aeb1b2</code></td></tr>
<tr><td>API-08</td><td>판정 정정</td><td>POST</td><td><code>/api/v1/inspections/{id}/corrections/</code></td><td><code>InspectionViewSet.corrections()</code></td><td>F-023</td><td>판정 정정</td><td>SCR-03-2</td><td>SCR-03-2-E06</td><td>#57 · <code>434df79</code></td></tr>
<tr><td>API-09</td><td>경보 수동 해소</td><td>POST</td><td><code>/api/v1/alerts/{id}/resolve/</code></td><td><code>AlertViewSet.resolve()</code></td><td>F-013</td><td>경보 해소</td><td>SCR-05</td><td>SCR-05-E04</td><td>#61 · <code>daa97ae</code></td></tr>
<tr><td>API-10</td><td>마감 조건 확인</td><td>GET</td><td><code>/api/v1/statistics/close-check/</code></td><td><code>StatisticsViewSet.close_check()</code></td><td>F-019</td><td>일일 마감</td><td>SCR-05</td><td>SCR-05-E09</td><td>코드 미구현</td></tr>
<tr><td>API-11</td><td>일일 마감</td><td>POST</td><td><code>/api/v1/statistics/close/</code></td><td><code>StatisticsViewSet.close()</code></td><td>F-019</td><td>일일 마감</td><td>SCR-05</td><td>SCR-05-E10</td><td>코드 미구현</td></tr>
<tr><td>API-12</td><td>일별 통계</td><td>GET</td><td><code>/api/v1/statistics/daily/</code></td><td><code>StatisticsViewSet.daily()</code></td><td>F-020</td><td>일별 통계</td><td>SCR-05</td><td>SCR-05-E08</td><td>코드 미구현</td></tr>
<tr><td rowspan="2">API-13</td><td rowspan="2">카메라 목록</td><td rowspan="2">GET</td><td rowspan="2"><code>/api/v1/devices/</code></td><td rowspan="2"><code>DeviceViewSet.list()</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-06</td><td>SCR-06-E01</td><td rowspan="2">#41 · <code>f77cc3a</code></td></tr>
<tr><td>F-021</td><td>감시 카메라 흐름 판단</td><td>SCR-06</td><td>SCR-06-E03</td></tr>
<tr><td>API-14</td><td>카메라 등록</td><td>POST</td><td><code>/api/v1/devices/</code></td><td><code>DeviceViewSet.create()</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-06</td><td>SCR-06-E07</td><td>#41 · <code>f77cc3a</code></td></tr>
<tr><td>API-15</td><td>이름 변경, 사용 중 지정·사용 중지</td><td>PATCH</td><td><code>/api/v1/devices/{id}/</code></td><td><code>DeviceViewSet.partial_update()</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-06</td><td>SCR-06-E02</td><td>#41 · <code>f77cc3a</code></td></tr>
<tr><td>API-16</td><td>카메라 경보 이력</td><td>GET</td><td><code>/api/v1/devices/{id}/alerts/</code></td><td><code>DeviceViewSet.alerts()</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-06</td><td>SCR-06-E04</td><td>#41 · <code>f77cc3a</code></td></tr>
<tr><td>API-17</td><td>토큰 재발급</td><td>POST</td><td><code>/api/v1/accounts/token/refresh/</code></td><td><code>TokenRefreshView.post()</code></td><td>F-001</td><td>회원가입·로그인</td><td>SCR-01-1</td><td>SCR-01-1-E04</td><td>#31 · <code>08a679f</code></td></tr>
<tr><td rowspan="2">API-18</td><td rowspan="2">내 정보</td><td rowspan="2">GET</td><td rowspan="2"><code>/api/v1/accounts/me/</code></td><td rowspan="2"><code>MeAPIView.get()</code></td><td>F-002</td><td>역할 구분</td><td>SCR-01-1</td><td>SCR-01-1-E04</td><td rowspan="2">#31 · <code>08a679f</code></td></tr>
<tr><td>F-004</td><td>AI 모델 등록·표시</td><td>SCR-02</td><td>SCR-02-E02</td></tr>
<tr><td rowspan="2">API-19</td><td rowspan="2">재검수 목록</td><td rowspan="2">GET</td><td rowspan="2"><code>/api/v1/reviews/</code></td><td rowspan="2"><code>ReviewViewSet.list()</code></td><td rowspan="2">F-014</td><td rowspan="2">육안 재검수 기록</td><td>SCR-04</td><td>SCR-04-E08</td><td rowspan="2">#95 · <code>ccb3df1</code></td></tr>
<tr><td>SCR-05</td><td>SCR-05-E06</td></tr>
<tr><td>API-20</td><td>정정 이력</td><td>GET</td><td><code>/api/v1/corrections/</code></td><td><code>CorrectionViewSet.list()</code></td><td>F-023</td><td>판정 정정</td><td>SCR-05</td><td>SCR-05-E06</td><td>#101 · <code>549a05f</code></td></tr>
<tr><td rowspan="11">WS-01</td><td rowspan="11">실시간 메시지</td><td rowspan="11">WebSocket</td><td rowspan="11"><code>/ws/inspection/</code></td><td rowspan="11"><code>InspectionConsumer</code></td><td>F-003</td><td>카메라 관리·연결 확인</td><td>SCR-05</td><td>SCR-05-E02</td><td rowspan="11">코드 미구현</td></tr>
<tr><td rowspan="3">F-010</td><td rowspan="3">실시간 판정 표시</td><td rowspan="3">SCR-02</td><td>SCR-02-E06</td></tr>
<tr><td>SCR-02-E07</td></tr>
<tr><td>SCR-02-E08</td></tr>
<tr><td>F-011</td><td>UNKNOWN 경보</td><td>SCR-02</td><td>SCR-02-E09</td></tr>
<tr><td rowspan="3">F-012</td><td rowspan="3">검사 공백 감지</td><td rowspan="2">SCR-02</td><td>SCR-02-E03</td></tr>
<tr><td>SCR-02-E09</td></tr>
<tr><td>SCR-05</td><td>SCR-05-E02</td></tr>
<tr><td>F-018</td><td>오늘 KPI 표시</td><td>SCR-02</td><td>SCR-02-E10</td></tr>
<tr><td>F-021</td><td>감시 카메라 흐름 판단</td><td>SCR-02</td><td>SCR-02-E04</td></tr>
<tr><td>F-022</td><td>감시 카메라 경보</td><td>SCR-05</td><td>SCR-05-E04</td></tr>
</tbody>
</table>

## 2. 요청 · 응답 JSON

<table>
<thead><tr><th>API ID</th><th>Method</th><th>Endpoint</th><th>요청 위치</th><th>요청 JSON 칸</th><th>응답 모양</th><th>응답 JSON 칸</th><th>Serializer (요청 · 응답)</th></tr></thead>
<tbody>
<tr><td>API-01</td><td>POST</td><td><code>/api/v1/accounts/signup/</code></td><td>본문</td><td><code>username</code>, <code>full_name</code>, <code>email</code>, <code>password</code>, <code>password_confirm</code></td><td>객체</td><td><code>id</code>, <code>username</code>, <code>full_name</code>, <code>email</code></td><td><code>SignupSerializer</code></td></tr>
<tr><td>API-02</td><td>POST</td><td><code>/api/v1/accounts/token/</code></td><td>본문</td><td><code>username</code>, <code>password</code></td><td>객체</td><td><code>refresh</code>, <code>access</code></td><td><code>LoginSerializer</code></td></tr>
<tr><td>API-03</td><td>POST</td><td><code>/api/v1/sessions/start/</code></td><td>-</td><td>없음</td><td>객체</td><td><code>id</code>, <code>status</code>, <code>interval_sec</code>, <code>started_by</code>, <code>started_by_name</code>, <code>started_at</code>, <code>ended_by</code>, <code>ended_by_name</code>, <code>ended_at</code>, <code>end_note</code></td><td><code>InspectionSessionSerializer</code></td></tr>
<tr><td>API-04</td><td>POST</td><td><code>/api/v1/sessions/stop/</code></td><td>본문</td><td><code>end_note</code></td><td>객체</td><td><code>id</code>, <code>status</code>, <code>interval_sec</code>, <code>started_by</code>, <code>started_by_name</code>, <code>started_at</code>, <code>ended_by</code>, <code>ended_by_name</code>, <code>ended_at</code>, <code>end_note</code></td><td><code>SessionStopSerializer</code><br><code>InspectionSessionSerializer</code></td></tr>
<tr><td>API-05</td><td>GET</td><td><code>/api/v1/inspection/live/</code></td><td>-</td><td>없음</td><td>객체</td><td><code>session</code>, <code>cameras[]</code>, <code>line_flowing</code>, <code>model_key</code>, <code>rule_version</code>, <code>recent[]</code>, <code>open_alerts[]</code>, <code>resolved_alerts_today[]</code>, <code>kpi</code></td><td><code>LiveStateSerializer</code></td></tr>
<tr><td>API-06</td><td>GET</td><td><code>/api/v1/inspections/</code></td><td>쿼리</td><td><code>from</code>, <code>to</code>, <code>decision</code>, <code>final</code>, <code>page</code></td><td>페이지 객체</td><td><code>count</code>, <code>next</code>, <code>previous</code>, <code>results[]</code><br><code>results[]</code> 칸: <code>id</code>, <code>status</code>, <code>scheduled_at</code>, <code>device_code</code>, <code>event_id</code>, <code>captured_at</code>, <code>decision</code>, <code>final_decision</code>, <code>final_source</code>, <code>max_confidence</code>, <code>detect_count</code>, <code>reasons</code>, <code>model_version</code>, <code>error_message</code>, <code>retry_count</code></td><td><code>InspectionHistoryQuerySerializer</code><br><code>InspectionHistorySerializer</code></td></tr>
<tr><td>API-06</td><td>GET</td><td><code>/api/v1/inspections/{id}/</code></td><td>경로</td><td><code>id</code></td><td>객체</td><td><code>id</code>, <code>status</code>, <code>scheduled_at</code>, <code>device_code</code>, <code>event_id</code>, <code>captured_at</code>, <code>decision</code>, <code>final_decision</code>, <code>final_source</code>, <code>max_confidence</code>, <code>detect_count</code>, <code>reasons</code>, <code>model_version</code>, <code>error_message</code>, <code>retry_count</code>, <code>request_key</code>, <code>frame_ref</code>, <code>predicted_label</code>, <code>rule_version</code>, <code>recorded_at</code>, <code>detections[]</code>, <code>review</code>, <code>corrections[]</code>, <code>finished_at</code>, <code>attempts[]</code></td><td><code>InspectionDetailSerializer</code></td></tr>
<tr><td>API-07</td><td>POST</td><td><code>/api/v1/reviews/</code></td><td>본문</td><td><code>inference_event</code>, <code>review_decision</code>, <code>note</code></td><td>객체</td><td><code>id</code>, <code>inference_event</code>, <code>review_decision</code>, <code>note</code>, <code>reviewer</code>, <code>reviewer_name</code>, <code>reviewed_at</code></td><td><code>ReviewCreateSerializer</code><br><code>ManualReviewSerializer</code></td></tr>
<tr><td>API-08</td><td>POST</td><td><code>/api/v1/inspections/{id}/corrections/</code></td><td>본문</td><td><code>after_decision</code>, <code>correction_reason</code></td><td>객체</td><td><code>id</code>, <code>inference_event</code>, <code>before_decision</code>, <code>after_decision</code>, <code>correction_reason</code>, <code>corrected_by</code>, <code>corrected_by_name</code>, <code>corrected_at</code></td><td><code>CorrectionCreateSerializer</code><br><code>DecisionCorrectionSerializer</code></td></tr>
<tr><td>API-09</td><td>POST</td><td><code>/api/v1/alerts/{id}/resolve/</code></td><td>본문</td><td><code>resolve_note</code></td><td>객체</td><td><code>id</code>, <code>alert_type</code>, <code>status</code>, <code>device_code</code>, <code>inference_event</code>, <code>message</code>, <code>gap_started_at</code>, <code>gap_ended_at</code>, <code>created_at</code>, <code>resolved_at</code>, <code>resolved_by_name</code>, <code>resolve_note</code></td><td><code>AlertResolveSerializer</code><br><code>AlertSerializer</code></td></tr>
<tr><td>API-10</td><td>GET</td><td><code>/api/v1/statistics/close-check/</code></td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
<tr><td>API-11</td><td>POST</td><td><code>/api/v1/statistics/close/</code></td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
<tr><td>API-12</td><td>GET</td><td><code>/api/v1/statistics/daily/</code></td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
<tr><td>API-13</td><td>GET</td><td><code>/api/v1/devices/</code></td><td>-</td><td>없음</td><td>객체 배열</td><td><code>id</code>, <code>device_code</code>, <code>device_name</code>, <code>device_role</code>, <code>device_type</code>, <code>is_active</code>, <code>last_seen_at</code>, <code>last_motion_at</code>, <code>motion_started_at</code>, <code>created_at</code>, <code>updated_at</code></td><td><code>DeviceSerializer</code></td></tr>
<tr><td>API-14</td><td>POST</td><td><code>/api/v1/devices/</code></td><td>본문</td><td><code>device_code</code>, <code>device_name</code>, <code>device_role</code>, <code>device_type</code>, <code>is_active</code></td><td>객체</td><td><code>id</code>, <code>device_code</code>, <code>device_name</code>, <code>device_role</code>, <code>device_type</code>, <code>is_active</code>, <code>last_seen_at</code>, <code>last_motion_at</code>, <code>motion_started_at</code>, <code>created_at</code>, <code>updated_at</code></td><td><code>DeviceSerializer</code></td></tr>
<tr><td>API-15</td><td>PATCH</td><td><code>/api/v1/devices/{id}/</code></td><td>본문</td><td><code>device_name</code>, <code>is_active</code></td><td>객체</td><td><code>id</code>, <code>device_code</code>, <code>device_name</code>, <code>device_role</code>, <code>device_type</code>, <code>is_active</code>, <code>last_seen_at</code>, <code>last_motion_at</code>, <code>motion_started_at</code>, <code>created_at</code>, <code>updated_at</code></td><td><code>DeviceUpdateSerializer</code><br><code>DeviceSerializer</code></td></tr>
<tr><td>API-16</td><td>GET</td><td><code>/api/v1/devices/{id}/alerts/</code></td><td>쿼리</td><td><code>days</code></td><td>객체 배열</td><td><code>id</code>, <code>alert_type</code>, <code>status</code>, <code>message</code>, <code>gap_started_at</code>, <code>gap_ended_at</code>, <code>created_at</code>, <code>resolved_at</code>, <code>resolved_by_name</code>, <code>resolve_note</code></td><td><code>DeviceAlertQuerySerializer</code><br><code>DeviceAlertSerializer</code></td></tr>
<tr><td>API-17</td><td>POST</td><td><code>/api/v1/accounts/token/refresh/</code></td><td>본문</td><td><code>refresh</code></td><td>객체</td><td><code>access</code></td><td><code>TokenRefreshSerializer</code></td></tr>
<tr><td>API-18</td><td>GET</td><td><code>/api/v1/accounts/me/</code></td><td>-</td><td>없음</td><td>객체</td><td><code>id</code>, <code>username</code>, <code>full_name</code>, <code>email</code>, <code>role</code></td><td><code>UserSerializer</code></td></tr>
<tr><td>API-19</td><td>GET</td><td><code>/api/v1/reviews/</code></td><td>쿼리</td><td><code>date</code></td><td>객체 배열</td><td><code>id</code>, <code>job_id</code>, <code>event_id</code>, <code>captured_at</code>, <code>device_code</code>, <code>review_decision</code>, <code>note</code>, <code>reviewer_name</code>, <code>reviewed_at</code>, <code>final_decision</code>, <code>final_source</code></td><td><code>ReviewListQuerySerializer</code><br><code>ReviewListSerializer</code></td></tr>
<tr><td>API-20</td><td>GET</td><td><code>/api/v1/corrections/</code></td><td>쿼리</td><td><code>date</code></td><td>객체 배열</td><td><code>id</code>, <code>job_id</code>, <code>event_id</code>, <code>captured_at</code>, <code>before_decision</code>, <code>after_decision</code>, <code>correction_reason</code>, <code>corrected_by_name</code>, <code>corrected_at</code></td><td><code>CorrectionListQuerySerializer</code><br><code>CorrectionListSerializer</code></td></tr>
<tr><td>WS-01</td><td>WebSocket</td><td><code>/ws/inspection/</code></td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>
</tbody>
</table>

| 항목 | 내용 |
|---|---|
| 형식 | 요청 · 응답 모두 JSON (`Content-Type: application/json`), 쿼리 · 경로 값은 주소에 |
| 칸 상세 | 타입 · 필수 · 컬럼 ID는 02 (인증 API는 인증개발 02) |
| 응답 JSON 칸 | 최상위 칸만. `[]`는 배열 칸 |
