# -*- coding: utf-8 -*-
"""모션 워커: 카메라별 ffmpeg 키프레임 디코딩(320x180 gray) → 프레임 차분 점수
- 점수: ROI 내부 픽셀 중 밝기차 > MOTION_PIXEL_DIFF 인 비율(%) , 1초 단위 저장(같은 초는 최대값)
- 이벤트: 점수 >= MOTION_THRESHOLD 시작, MOTION_END_SEC 동안 미만이면 종료
- 이벤트 시작 시 go2rtc 스냅샷 저장(썸네일) + 텔레그램 sendPhoto (카메라별 쿨다운)
"""
import json
import sqlite3
import subprocess
import threading
import time

import httpx
import numpy as np

from conf import (CAMS, DB_PATH, THUMB_DIR, DATA_DIR, RTSP_BASE, GO2RTC_API, RETENTION_DAYS,
                  BOT_TOKEN, CHAT_ID, NOTIFY_COOLDOWN, MOTION_PIXEL_DIFF, MOTION_THRESHOLD,
                  MOTION_END_SEC, SCORE_SAVE_MIN, log)

W, H = 320, 180
FRAME_SIZE = W * H
roi_version = {c: 0 for c in CAMS}   # api 가 ROI 저장 시 증가 → 워커가 마스크 재로딩
_notify_lock = threading.Lock()
_last_notify = {}                    # 카메라별 마지막 텔레그램 발송 시각


def db():
    # 스레드/요청마다 새 연결 (WAL: 읽기/쓰기 동시성)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def init_db():
    con = db()
    con.executescript("""
        CREATE TABLE IF NOT EXISTS scores(
            cam TEXT NOT NULL, ts INTEGER NOT NULL, score REAL NOT NULL,
            PRIMARY KEY(cam, ts)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cam TEXT NOT NULL, start_ts INTEGER NOT NULL, end_ts INTEGER, peak REAL NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS ix_events_cam_start ON events(cam, start_ts);
        CREATE TABLE IF NOT EXISTS roi(
            cam TEXT PRIMARY KEY, polygons TEXT NOT NULL, updated INTEGER NOT NULL);
    """)
    # 비정상 종료로 열린 채 남은 이벤트 마감
    con.execute("UPDATE events SET end_ts = start_ts WHERE end_ts IS NULL")
    con.commit()
    con.close()


def build_mask(polygons):
    # 정규화 좌표(0~1) 다각형 목록 → 320x180 bool 마스크 (빈 목록 = 전체 영역)
    if not polygons:
        return np.ones((H, W), dtype=bool)
    ys, xs = np.mgrid[0:H, 0:W]
    px, py = (xs + 0.5) / W, (ys + 0.5) / H
    mask = np.zeros((H, W), dtype=bool)
    for poly in polygons:
        if len(poly) < 3:
            continue
        inside = np.zeros((H, W), dtype=bool)
        j = len(poly) - 1
        # 레이캐스팅 point-in-polygon (벡터화)
        for i in range(len(poly)):
            xi, yi = poly[i]
            xj, yj = poly[j]
            dy = (yj - yi) if yj != yi else 1e-12
            cross = ((yi > py) != (yj > py)) & (px < (xj - xi) * (py - yi) / dy + xi)
            inside ^= cross
            j = i
        mask |= inside
    return mask


def load_mask(con, cam):
    row = con.execute("SELECT polygons FROM roi WHERE cam=?", (cam,)).fetchone()
    return build_mask(json.loads(row[0]) if row else [])


def snapshot(cam):
    # go2rtc 원본 해상도 JPEG 스냅샷
    r = httpx.get(f"{GO2RTC_API}/api/frame.jpeg", params={"src": cam}, timeout=15)
    r.raise_for_status()
    return r.content


def on_event_start(cam, ev_id, ts):
    # 이벤트 시작 처리: 썸네일 저장 → 쿨다운 확인 → 텔레그램 발송 (별도 스레드)
    try:
        img = snapshot(cam)
        (THUMB_DIR / f"{ev_id}.jpg").write_bytes(img)
    except Exception as e:
        log("motion", cam, "스냅샷 실패:", type(e).__name__)
        return
    if not BOT_TOKEN or not CHAT_ID:
        return
    with _notify_lock:
        if ts - _last_notify.get(cam, 0) < NOTIFY_COOLDOWN:
            return
        _last_notify[cam] = ts
    caption = f"[{cam}] 모션 감지 {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))}"
    try:
        r = httpx.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                       data={"chat_id": CHAT_ID, "caption": caption},
                       files={"photo": (f"{cam}.jpg", img, "image/jpeg")}, timeout=20)
        log("motion", cam, f"텔레그램 발송 status={r.status_code}")
    except Exception as e:
        # 예외 메시지에 토큰 포함 URL 이 들어가므로 타입만 기록
        log("motion", cam, "텔레그램 실패:", type(e).__name__)


class MotionWorker(threading.Thread):
    def __init__(self, cam):
        super().__init__(daemon=True, name=f"motion-{cam}")
        self.cam = cam

    def run(self):
        # 끊김/오류 시 5초 후 재시작
        while True:
            try:
                self.loop()
            except Exception as e:
                log("motion", self.cam, "워커 오류:", repr(e))
            log("motion", self.cam, "스트림 종료, 5초 후 재시도")
            time.sleep(5)

    def loop(self):
        cam = self.cam
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-rtsp_transport", "tcp", "-timeout", "10000000",
            "-skip_frame", "nokey",                  # 키프레임만 디코딩 (CPU 절감)
            "-i", f"{RTSP_BASE}/{cam}",
            "-an", "-vf", f"scale={W}:{H}:flags=area,format=gray",
            "-fps_mode", "passthrough",              # 프레임 복제/드롭 없음
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ]
        con = db()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, bufsize=FRAME_SIZE * 4)
        log("motion", cam, "모션 감지 시작")
        prev, mask, ver = None, None, -1
        pending, last_flush = [], time.time()
        ev_id, ev_peak, last_motion = None, 0.0, 0
        try:
            while True:
                buf = p.stdout.read(FRAME_SIZE)
                if len(buf) < FRAME_SIZE:
                    break                                  # EOF = ffmpeg 종료
                if ver != roi_version[cam]:                # ROI 변경 반영
                    ver = roi_version[cam]
                    mask = load_mask(con, cam)
                    mask_px = int(mask.sum())
                cur = np.frombuffer(buf, dtype=np.uint8).reshape(H, W).astype(np.int16)
                now = int(time.time())
                if prev is None:
                    prev = cur
                    continue
                changed = np.abs(cur - prev) > MOTION_PIXEL_DIFF
                prev = cur
                score = round(float(changed[mask].sum()) * 100.0 / mask_px, 2) if mask_px else 0.0

                if score >= SCORE_SAVE_MIN:
                    pending.append((cam, now, score))

                # 이벤트 시작/연장
                if score >= MOTION_THRESHOLD:
                    last_motion = now
                    if ev_id is None:
                        ev_id = con.execute("INSERT INTO events(cam, start_ts, peak) VALUES(?,?,?)",
                                            (cam, now, score)).lastrowid
                        con.commit()
                        ev_peak = score
                        log("motion", cam, f"이벤트 시작 id={ev_id} score={score}")
                        threading.Thread(target=on_event_start, args=(cam, ev_id, now), daemon=True).start()
                    else:
                        ev_peak = max(ev_peak, score)
                # 이벤트 종료
                if ev_id is not None and now - last_motion >= MOTION_END_SEC:
                    self.close_event(con, ev_id, last_motion, ev_peak)
                    ev_id = None
                # 점수 5초마다 일괄 저장
                if pending and time.time() - last_flush >= 5:
                    self.flush(con, pending)
                    pending, last_flush = [], time.time()
        finally:
            if ev_id is not None:
                self.close_event(con, ev_id, last_motion, ev_peak)
            if pending:
                self.flush(con, pending)
            p.kill()
            p.wait()
            con.close()

    def flush(self, con, rows):
        # 같은 초 중복 시 최대값 유지 (SQLite UPSERT)
        con.executemany("INSERT INTO scores(cam, ts, score) VALUES(?,?,?) "
                        "ON CONFLICT(cam, ts) DO UPDATE SET score = MAX(score, excluded.score)", rows)
        con.commit()

    def close_event(self, con, ev_id, end_ts, peak):
        con.execute("UPDATE events SET end_ts=?, peak=? WHERE id=?", (end_ts, peak, ev_id))
        con.commit()
        log("motion", self.cam, f"이벤트 종료 id={ev_id} peak={peak}")


def cleanup_loop():
    # 1시간마다 보존일 초과 점수/이벤트/썸네일 삭제
    while True:
        try:
            cutoff = int(time.time()) - RETENTION_DAYS * 86400
            con = db()
            ids = [r[0] for r in con.execute("SELECT id FROM events WHERE start_ts < ?", (cutoff,))]
            con.execute("DELETE FROM scores WHERE ts < ?", (cutoff,))
            con.execute("DELETE FROM events WHERE start_ts < ?", (cutoff,))
            con.commit()
            con.close()
            for i in ids:
                (THUMB_DIR / f"{i}.jpg").unlink(missing_ok=True)
            if ids:
                log("motion", f"보존일 초과 이벤트 {len(ids)}건 삭제")
        except Exception as e:
            log("motion", "정리 오류:", repr(e))
        time.sleep(3600)


def start_all():
    # api 시작 시 1회 호출
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    for c in CAMS:
        MotionWorker(c).start()
    threading.Thread(target=cleanup_loop, daemon=True, name="cleanup").start()
