# -*- coding: utf-8 -*-
"""공통 설정: docker-compose env_file(.env)로 주입된 환경변수를 한 곳에서 읽는다."""
import os
import time
from pathlib import Path


def _cams():
    # CAMERAS="cam1=192.168.0.101,cam2=192.168.0.102" → ["cam1", "cam2"]
    out = []
    for item in os.getenv("CAMERAS", "").split(","):
        item = item.strip()
        if "=" in item:
            out.append(item.split("=", 1)[0].strip())
    return out


def log(tag, *msg):
    # stdout 한 줄 로그 (Dozzle 수집용)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), f"[{tag}]", *msg, flush=True)


CAMS = _cams()

# 컨테이너 내부 경로 (호스트 경로는 compose 볼륨에서 매핑)
REC_DIR = Path("/rec")
DATA_DIR = Path("/data")
DB_PATH = DATA_DIR / "nvr.db"
THUMB_DIR = DATA_DIR / "thumbs"

# go2rtc 로컬 엔드포인트
RTSP_BASE = "rtsp://127.0.0.1:8554"
GO2RTC_API = "http://127.0.0.1:1984"

# 녹화/보존
SEGMENT_SEC = 60
RETENTION_DAYS = max(1, int(os.getenv("RETENTION_DAYS", "14")))
MIN_FREE_GB = float(os.getenv("MIN_FREE_GB", "50"))

# 로그인
NVR_USER = os.getenv("NVR_USER", "admin")
NVR_PASS = os.getenv("NVR_PASS", "")
SECRET_KEY = os.getenv("SECRET_KEY", "")
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "168"))

# 텔레그램
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
CHAT_ID = os.getenv("CHAT_ID", "")
NOTIFY_COOLDOWN = int(os.getenv("NOTIFY_COOLDOWN", "60"))

# 모션
MOTION_PIXEL_DIFF = int(os.getenv("MOTION_PIXEL_DIFF", "25"))
MOTION_THRESHOLD = float(os.getenv("MOTION_THRESHOLD", "1.5"))
MOTION_END_SEC = int(os.getenv("MOTION_END_SEC", "10"))
SCORE_SAVE_MIN = float(os.getenv("SCORE_SAVE_MIN", "0.1"))
