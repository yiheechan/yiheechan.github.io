# -*- coding: utf-8 -*-
"""녹화기: go2rtc RTSP → ffmpeg -c copy → /rec/{cam}/{YYYYMMDD}/{HHMMSS}.mp4 (60초 세그먼트)
- ffmpeg 종료/끊김 시 5초 후 재시도
- 파일 갱신이 STALL_SEC 이상 멈추면 ffmpeg 재시작 (RTSP 무응답 대비)
- 보존일 초과 / 여유공간 부족 시 날짜 폴더 단위 삭제
"""
import datetime as dt
import shutil
import signal
import subprocess
import sys
import threading
import time

from conf import CAMS, REC_DIR, RTSP_BASE, SEGMENT_SEC, RETENTION_DAYS, MIN_FREE_GB, log

STALL_SEC = 30          # 파일 갱신 정지 판단 기준(초)
RETRY_SEC = 5           # 재시도 대기(초)
stopping = False        # 컨테이너 종료 중 플래그
procs = {}              # 카메라별 실행 중 ffmpeg 프로세스


def day_str(offset=0):
    # 오늘(+offset일) YYYYMMDD
    return (dt.date.today() + dt.timedelta(days=offset)).strftime("%Y%m%d")


def ensure_dirs():
    # segment muxer 는 strftime 경로의 폴더를 만들지 않으므로 오늘/내일 폴더를 미리 생성
    for cam in CAMS:
        for off in (0, 1):
            (REC_DIR / cam / day_str(off)).mkdir(parents=True, exist_ok=True)


def latest_mtime(cam):
    # 오늘 폴더 내 가장 최근 수정 시각 (워치독용)
    d = REC_DIR / cam / day_str()
    try:
        return max((f.stat().st_mtime for f in d.glob("*.mp4")), default=0)
    except FileNotFoundError:
        return 0


def ffmpeg_cmd(cam):
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin",
        "-rtsp_transport", "tcp",
        "-timeout", "10000000",                 # RTSP 소켓 무응답 10초 시 종료(마이크로초)
        "-i", f"{RTSP_BASE}/{cam}",
        "-map", "0:v:0",                        # 영상만 (C400G 오디오 코덱 mp4 호환성 회피)
        "-c", "copy",                           # 재인코딩 없음
        "-tag:v", "hvc1",                       # Safari/Chrome HEVC mp4 재생 호환 태그
        "-f", "segment",
        "-segment_time", str(SEGMENT_SEC),
        "-segment_atclocktime", "1",            # 정각(분 단위) 기준으로 분할
        "-reset_timestamps", "1",               # 세그먼트마다 0초부터 시작
        "-segment_format", "mp4",
        "-segment_format_options", "movflags=+faststart",  # moov 앞쪽 배치 → Range 재생 즉시 시작
        "-strftime", "1",
        str(REC_DIR / cam / "%Y%m%d" / "%H%M%S.mp4"),
    ]


def record(cam):
    # 카메라 1대 녹화 루프 (무한 재시도)
    while not stopping:
        ensure_dirs()
        started = time.time()
        log("recorder", cam, "녹화 시작")
        p = subprocess.Popen(ffmpeg_cmd(cam), stdin=subprocess.DEVNULL)
        procs[cam] = p
        while p.poll() is None and not stopping:
            time.sleep(5)
            # 시작 후 유예시간 경과 + 파일 갱신 정지 → 정상 종료 시도 후 강제 종료
            if time.time() - started > STALL_SEC * 2 and time.time() - latest_mtime(cam) > STALL_SEC:
                log("recorder", cam, f"파일 갱신 {STALL_SEC}초 이상 정지 → ffmpeg 재시작")
                stop_proc(p)
        p.wait()
        if stopping:
            break
        log("recorder", cam, f"ffmpeg 종료(code={p.returncode}), {RETRY_SEC}초 후 재시도")
        time.sleep(RETRY_SEC)


def stop_proc(p):
    # SIGTERM → ffmpeg 가 현재 mp4 를 마감(moov 기록), 10초 내 미종료 시 SIGKILL
    p.terminate()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()


def day_dirs():
    # 전체 카메라의 날짜 폴더 목록 [(YYYYMMDD, Path)]
    out = []
    for cam in CAMS:
        cdir = REC_DIR / cam
        if cdir.is_dir():
            out += [(d.name, d) for d in cdir.iterdir() if d.is_dir() and len(d.name) == 8 and d.name.isdigit()]
    return out


def cleanup():
    # 1) 보존일 초과 삭제: 오늘 포함 RETENTION_DAYS 일만 유지
    cutoff = day_str(-(RETENTION_DAYS - 1))
    for name, path in day_dirs():
        if name < cutoff:
            shutil.rmtree(path, ignore_errors=True)
            log("recorder", f"보존일 초과 삭제: {path}")
    # 2) 여유공간 부족 시 가장 오래된 날짜(오늘 제외)부터 삭제
    while shutil.disk_usage(REC_DIR).free < MIN_FREE_GB * 1e9:
        old = sorted({n for n, _ in day_dirs() if n < day_str()})
        if not old:
            log("recorder", "여유공간 부족하나 삭제할 과거 녹화 없음")
            break
        for name, path in day_dirs():
            if name == old[0]:
                shutil.rmtree(path, ignore_errors=True)
        log("recorder", f"여유공간 부족 → {old[0]} 삭제")


def housekeeping():
    # 1분마다 폴더 생성, 10분마다 정리
    n = 0
    while not stopping:
        try:
            ensure_dirs()
            if n % 10 == 0:
                cleanup()
        except Exception as e:
            log("recorder", "정리 작업 오류:", repr(e))
        n += 1
        time.sleep(60)


def on_term(*_):
    # docker stop(SIGTERM) 시 모든 ffmpeg 정상 마감 후 종료
    global stopping
    stopping = True
    log("recorder", "종료 신호 수신 → ffmpeg 마감 중")
    for p in list(procs.values()):
        if p.poll() is None:
            stop_proc(p)
    sys.exit(0)


if __name__ == "__main__":
    if not CAMS:
        log("recorder", "CAMERAS 설정 없음 → 종료")
        sys.exit(1)
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    ensure_dirs()
    threading.Thread(target=housekeeping, daemon=True).start()
    for c in CAMS:
        threading.Thread(target=record, args=(c,), daemon=True).start()
        log("recorder", c, "스레드 시작")
    while True:
        time.sleep(3600)
