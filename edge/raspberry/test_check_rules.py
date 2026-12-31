"""
check_rules.py 확인 (Python 기본 기능만, Pi · PC 어디서나): python3 -m unittest -v test_check_rules
서버 응답은 손으로 만든 값, Pi 시각은 숫자(초)로 넣음
"""

import unittest

from check_rules import Check


def data(now="12:00:00", **values):
    """
    서버 응답 모양 (GET /api/v1/signal/status/). 시각은 2026-12-10 한국시간 HH:MM:SS로 줄여 씀
    """
    full = {
        "now": now,
        "monitor": {"last_seen_at": None},
        "session": None,
        "frame_at": None,
        "job": None,
        "open_alerts": 0,
        "pending_reviews": 0,
    }
    full.update(values)

    def stamp(value):
        if isinstance(value, str) and len(value) == 8 and value[2] == ":":
            return f"2026-12-10T{value}+09:00"
        if isinstance(value, dict):
            return {key: stamp(item) for key, item in value.items()}
        return value

    return {key: stamp(value) for key, value in full.items()}


def session(status="RUNNING", started="08:00:37", ended=None, interval=60):
    return {
        "status": status,
        "started_at": started,
        "ended_at": ended,
        "interval_sec": interval,
    }


def job(job_id, status="PENDING", captured="12:01:00", started=None, finished=None):
    return {
        "id": job_id,
        "status": status,
        "captured_at": captured,
        "created_at": captured[:6] + "03",
        "started_at": started,
        "finished_at": finished,
    }


class Runner:
    """
    Pi 시각 t(초)에 응답 하나씩 넣기. 요청은 응답 1초 전에 보낸 것으로 봄
    """

    def __init__(self, mode, t=100.0):
        self.check = Check(mode, t)
        self.t = t
        self.lines = []

    def tick(self, response, seconds=1):
        self.t += seconds
        self.lines += self.check.update(response, self.t - 1, self.t)
        return self.check

    def states(self):
        return [item["state"] for item in self.check.items]


class OnCheckTest(unittest.TestCase):
    def running(self, **values):
        base = {
            "monitor": {"last_seen_at": "12:00:05"},
            "session": session(),
            "frame_at": "12:01:00",
            "job": job(7, "SUCCESS", started="12:01:04", finished="12:01:05"),
        }
        base.update(values)
        return base

    def test_all_green_one_by_one_then_off(self):
        # 이미 다 돌고 있으면 항목마다 초록 2초씩 → 모두 초록 → 10초 뒤 불 끔
        run = Runner("on")
        run.tick(data("12:00:00", **self.running(frame_at=None, job=None)))
        self.assertEqual(run.states()[0], "green")
        self.assertEqual(run.check.lamp(run.t), "green")
        values = self.running()
        for _ in range(40):
            run.tick(data("12:01:10", **values))
            if run.check.result:
                break
        self.assertEqual(run.check.result, "green")
        self.assertEqual(run.states(), ["green"] * 7)
        self.assertEqual(run.check.job_id, 7)
        self.assertEqual(run.check.lamp(run.t), "green")
        self.assertEqual(run.check.lamp(run.t + 10), "off")
        self.assertEqual(len(run.lines), 8)
        self.assertEqual(run.lines[-1], "[켜짐 확인] 모두 확인")

    def test_green_holds_two_seconds_before_next(self):
        run = Runner("on")
        run.tick(data(**self.running()))
        self.assertEqual(run.check.index, 0)
        run.tick(data(**self.running()))
        self.assertEqual(run.check.index, 0)
        self.assertEqual(run.check.lamp(run.t), "green")
        run.tick(data(**self.running()))
        self.assertEqual(run.check.index, 1)

    def test_only_new_monitor_value(self):
        # 감시 카메라 값은 기준 시각(첫 응답의 서버 시각) 뒤에 새로 온 것만
        run = Runner("on")
        old = {"monitor": {"last_seen_at": "11:59:55"}}
        for _ in range(3):
            run.tick(data("12:00:00", **old))
        self.assertEqual(run.check.index, 1)
        run.tick(data("12:00:03", **old))
        self.assertEqual(run.states()[1], "checking")
        self.assertIn("새 값을 기다림", run.check.items[1]["note"])
        run.tick(data("12:00:05", monitor={"last_seen_at": "12:00:05"}))
        self.assertEqual(run.states()[1], "green")

    def test_monitor_stops_red_after_30_seconds(self):
        run = Runner("on")
        stale = {"monitor": {"last_seen_at": "11:59:55"}}
        for _ in range(3):
            run.tick(data("12:00:00", **stale))
        for _ in range(29):
            run.tick(data("12:00:30", **stale))
        self.assertIsNone(run.check.result)
        run.tick(data("12:00:31", **stale))
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states(), ["green", "red"] + ["wait"] * 5)
        self.assertEqual(run.check.lamp(run.t + 999), "red")
        self.assertTrue(
            run.lines[-1].startswith("[켜짐 확인] 2/7 감시 카메라 빨강: 30초")
        )

    def test_session_already_running_passes(self):
        # 13:00 재가동: 세션이 08:00부터 열려 있어도 지금 가동 중이면 바로 초록
        run = Runner("on")
        values = self.running(
            monitor={"last_seen_at": "13:00:01"}, frame_at=None, job=None
        )
        for _ in range(7):
            run.tick(data("13:00:00", **values))
        self.assertEqual(run.states()[2], "green")
        # 사진 · 요청 기준은 세션 시작이 아니라 기준 시각(13:00:00)
        self.assertEqual(run.check.base.strftime("%H:%M:%S"), "13:00:00")

    def test_photo_after_session_start(self):
        # 아침: [켜짐 확인] 뒤에 [검사 시작] → 사진 기준은 세션 시작
        run = Runner("on")
        for _ in range(6):
            run.tick(data("07:59:00", monitor={"last_seen_at": "07:59:30"}))
        self.assertEqual(run.check.index, 2)
        self.assertEqual(run.states()[2], "checking")
        run.tick(
            data("08:00:40", monitor={"last_seen_at": "08:00:35"}, session=session())
        )
        self.assertEqual(run.states()[2], "green")
        self.assertEqual(run.check.base.strftime("%H:%M:%S"), "08:00:37")

    def test_photo_waits_two_intervals(self):
        run = Runner("on")
        values = self.running(frame_at="11:59:00", job=None)
        for _ in range(7):
            run.tick(data("12:00:00", **values))
        self.assertEqual(run.check.index, 3)
        for _ in range(119):
            run.tick(data("12:00:30", **values))
        self.assertIsNone(run.check.result)
        run.tick(data("12:02:00", **values))
        self.assertEqual(run.check.result, "red")
        self.assertIn("120초", run.check.items[3]["note"])

    def test_job_from_new_photo_is_pinned(self):
        # 기준 뒤 사진의 첫 요청을 붙잡고 6 · 7번은 그 요청만 봄 (다음 요청이 보여도 섞지 않음)
        run = Runner("on")
        old_job = job(6, "SUCCESS", captured="11:59:00", started="11:59:04")
        values = self.running(frame_at="11:59:00", job=old_job)
        for _ in range(9):
            run.tick(data("12:00:00", **values))
        run.tick(data("12:00:01", **self.running(frame_at="12:00:01", job=old_job)))
        self.assertEqual(run.states()[3], "green")
        for _ in range(3):
            run.tick(data("12:00:02", **self.running(frame_at="12:00:01", job=old_job)))
        self.assertEqual(run.states()[4], "checking")
        self.assertIsNone(run.check.job_id)
        new_job = job(7, "PENDING", captured="12:00:01")
        run.tick(data("12:00:05", **self.running(frame_at="12:00:01", job=new_job)))
        self.assertEqual(run.check.job_id, 7)
        for _ in range(3):
            run.tick(data("12:00:08", **self.running(job=new_job)))
        self.assertEqual(run.states()[5], "checking")
        other = job(8, "RUNNING", captured="12:01:00", started="12:01:04")
        run.tick(data("12:01:05", **self.running(job=other)))
        self.assertEqual(run.states()[5], "checking")
        self.assertIn("7번", run.check.items[5]["note"])
        done = job(
            7, "SUCCESS", captured="12:00:01", started="12:00:09", finished="12:00:10"
        )
        for _ in range(6):
            run.tick(data("12:01:06", **self.running(job=done)))
        self.assertEqual(run.check.result, "green")

    def test_failed_job_red_at_once(self):
        run = Runner("on")
        failed = job(
            7, "FAILED", captured="12:00:01", started="12:00:04", finished="12:00:30"
        )
        values = self.running(frame_at="12:00:01", job=failed)
        for _ in range(20):
            run.tick(data("12:00:00", **values))
            if run.check.result:
                break
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states(), ["green"] * 6 + ["red"])
        self.assertEqual(run.check.items[6]["note"], "요청 7번 검사 실패")

    def test_no_response_platform_red(self):
        # 터널이 끊겨 응답이 없으면 1번 플랫폼이 10초 뒤 빨강
        run = Runner("on")
        for _ in range(9):
            run.tick(None)
        self.assertIsNone(run.check.result)
        run.tick(None)
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states()[0], "red")
        self.assertIn("플랫폼 응답 없음", run.check.items[0]["note"])

    def test_response_lost_mid_check(self):
        # 중간에 끊기면 그때 항목이 빨강 (지난 값으로 초록을 내지 않음)
        run = Runner("on")
        for _ in range(3):
            run.tick(data("12:00:00", monitor={"last_seen_at": "11:59:55"}))
        for _ in range(10):
            run.tick(None)
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states()[1], "red")
        self.assertIn("플랫폼 응답 없음", run.check.items[1]["note"])

    def test_response_sent_before_press_ignored(self):
        # 누르기 전에 보낸 요청의 응답은 기준 시각으로 쓰지 않음
        check = Check("on", 100.0)
        check.update(data("11:59:59"), 99.5, 100.2)
        self.assertIsNone(check.t0)
        check.update(data("12:00:01"), 100.3, 101.0)
        self.assertEqual(check.t0.strftime("%H:%M:%S"), "12:00:01")


class OffCheckTest(unittest.TestCase):
    stopped = session("STOPPED", ended="17:20:00")

    def test_all_green(self):
        # [검사 종료]를 먼저 눌러도 지금 가동 세션이 없으면 바로 초록,
        # 종료한 지 이미 70초가 지났으면 사진 멈춤도 바로 초록 (서버 시각끼리 비교)
        run = Runner("off")
        values = {"session": self.stopped, "frame_at": "17:19:00"}
        for _ in range(9):
            run.tick(data("17:25:00", **values))
            if run.check.result:
                break
        self.assertEqual(run.check.result, "green")
        self.assertEqual(run.states(), ["green"] * 3)
        self.assertIn("70초 동안 새 사진 없음", run.check.items[1]["note"])
        self.assertEqual(run.lines[-1], "[꺼짐 확인] 모두 확인")

    def test_watch_until_70_seconds_after_end(self):
        # 방금 종료했으면 종료 시각부터 70초가 될 때까지 지켜봄
        run = Runner("off")
        for second in range(60):
            run.tick(data(f"17:20:{second:02d}", session=self.stopped))
        self.assertEqual(run.states()[1], "checking")
        self.assertIn("지켜보는 중", run.check.items[1]["note"])
        for second in range(9):
            run.tick(data(f"17:21:{second:02d}", session=self.stopped))
        self.assertEqual(run.states()[1], "checking")
        run.tick(data("17:21:10", session=self.stopped))
        self.assertEqual(run.states()[1], "green")

    def test_waits_for_end(self):
        # 종료 보고를 적는 동안 5분까지 기다림
        run = Runner("off")
        for _ in range(299):
            run.tick(data("17:20:00", session=session()))
        self.assertIsNone(run.check.result)
        run.tick(data("17:25:00", session=session()))
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states()[0], "red")
        self.assertIn("300초", run.check.items[0]["note"])

    def test_photo_after_end_red(self):
        run = Runner("off")
        for _ in range(5):
            run.tick(data("17:20:30", session=self.stopped, frame_at="17:19:00"))
        self.assertEqual(run.states()[1], "checking")
        run.tick(data("17:20:35", session=self.stopped, frame_at="17:20:35"))
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.check.items[1]["note"], "종료 뒤 사진 17:20:35")

    def test_remaining_work_red_then_new_check(self):
        run = Runner("off")
        values = {"session": self.stopped, "open_alerts": 1, "pending_reviews": 2}
        for _ in range(90):
            run.tick(data("17:25:00", **values))
            if run.check.result:
                break
        self.assertEqual(run.check.result, "red")
        self.assertEqual(run.states(), ["green", "green", "red"])
        self.assertIn("열린 경보 1 · 재검수 대기 2", run.check.items[2]["note"])
        # 대시보드에서 해소한 뒤 [꺼짐 확인]을 다시 누르면 새 확인
        again = Runner("off", run.t)
        for _ in range(80):
            again.tick(data("17:30:00", session=self.stopped))
            if again.check.result:
                break
        self.assertEqual(again.check.result, "green")


if __name__ == "__main__":
    unittest.main()
