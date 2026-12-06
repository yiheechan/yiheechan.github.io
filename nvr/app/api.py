# -*- coding: utf-8 -*-
"""NVR API (FastAPI + SQLite)
- 인증: 단일 계정(.env) + HMAC 서명 세션쿠키 (재시작해도 유지)
- nginx auth_request 용 /api/auth/check (go2rtc 라이브 보호)
- 카메라/세그먼트/점수/이벤트/ROI 조회, mp4 Range 스트리밍
"""
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

import motion
from conf import (CAMS, REC_DIR, THUMB_DIR, SEGMENT_SEC, NVR_USER, NVR_PASS, SECRET_KEY,
                  SESSION_HOURS, MOTION_THRESHOLD, log)

COOKIE = "nvr_session"
DATE_RE = re.compile(r"\d{8}")          # YYYYMMDD
FILE_RE = re.compile(r"\d{6}\.mp4")     # HHMMSS.mp4
CHUNK = 256 * 1024                      # 스트리밍 청크 크기
_secret = SECRET_KEY or secrets.token_hex(32)


@asynccontextmanager
async def lifespan(_app):
    if not SECRET_KEY:
        log("api", "SECRET_KEY 미설정 → 임시 키 사용 (재시작 시 재로그인 필요)")
    if not NVR_PASS:
        log("api", "NVR_PASS 미설정 → 로그인 불가")
    motion.start_all()
    log("api", f"시작: 카메라 {CAMS}")
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ---------------- 인증 ----------------
def _sign(msg):
    return hmac.new(_secret.encode(), msg.encode(), hashlib.sha256).hexdigest()


def make_token(user):
    # 형식: user|만료epoch|서명
    msg = f"{user}|{int(time.time()) + SESSION_HOURS * 3600}"
    return f"{msg}|{_sign(msg)}"


def valid_token(tok):
    try:
        user, exp, sig = (tok or "").split("|")
    except ValueError:
        return False
    return hmac.compare_digest(sig, _sign(f"{user}|{exp}")) and int(exp) > time.time()


def require_login(request: Request):
    if not valid_token(request.cookies.get(COOKIE)):
        raise HTTPException(401, "로그인 필요")


class LoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginBody, response: Response):
    ok_user = hmac.compare_digest(body.username.encode(), NVR_USER.encode())
    ok_pass = bool(NVR_PASS) and hmac.compare_digest(body.password.encode(), NVR_PASS.encode())
    if not (ok_user and ok_pass):
        time.sleep(1)  # 무차별 대입 지연
        log("api", "로그인 실패")
        raise HTTPException(401, "아이디 또는 비밀번호 불일치")
    response.set_cookie(COOKIE, make_token(body.username), max_age=SESSION_HOURS * 3600,
                        httponly=True, samesite="lax", path="/")
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/check")
def auth_check(request: Request):
    # nginx auth_request: 2xx 통과, 401 차단
    return Response(status_code=204 if valid_token(request.cookies.get(COOKIE)) else 401)


# ---------------- 인증 필요 API ----------------
api = APIRouter(prefix="/api", dependencies=[Depends(require_login)])


def q(sql, args=()):
    # 단발 조회 헬퍼
    con = motion.db()
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def check_cam(cam):
    if cam not in CAMS:
        raise HTTPException(404, "카메라 없음")


def day_range(date):
    # YYYYMMDD → (그날 00:00 epoch, 다음날 00:00 epoch), 컨테이너 TZ 기준
    if not DATE_RE.fullmatch(date):
        raise HTTPException(400, "date 형식 YYYYMMDD")
    s = int(dt.datetime.strptime(date, "%Y%m%d").timestamp())
    return s, s + 86400


@api.get("/me")
def me():
    return {"ok": True}


@api.get("/cameras")
def cameras():
    return {"cameras": [{"id": c} for c in CAMS], "motion_threshold": MOTION_THRESHOLD}


@api.get("/segments")
def segments(cam: str, date: str):
    # 날짜별 세그먼트 목록. end = 파일 최종 수정시각(세그먼트 마감 시각) 기준
    check_cam(cam)
    day_range(date)
    d = REC_DIR / cam / date
    if not d.is_dir():
        return []
    now, out = time.time(), []
    for f in sorted(d.glob("*.mp4")):
        if not FILE_RE.fullmatch(f.name):
            continue
        try:
            st = f.stat()
        except FileNotFoundError:
            continue
        # 기록 중(3초 이내 수정) 또는 빈 파일 제외
        if now - st.st_mtime < 3 or st.st_size < 4096:
            continue
        start = int(dt.datetime.strptime(date + f.name[:6], "%Y%m%d%H%M%S").timestamp())
        end = min(st.st_mtime, start + SEGMENT_SEC + 5)
        out.append({"name": f.name, "start": start, "end": round(max(end, start + 1), 1)})
    return out


@api.get("/scores")
def scores(cam: str, date: str, bucket: int = 60):
    # 모션 점수: bucket 초 단위 최대값 [[ts, score], ...]
    check_cam(cam)
    s, e = day_range(date)
    bucket = min(max(bucket, 1), 3600)
    rows = q("SELECT (ts / ?) * ? AS b, MAX(score) FROM scores WHERE cam=? AND ts>=? AND ts<? "
             "GROUP BY b ORDER BY b", (bucket, bucket, cam, s, e))
    return [[r[0], r[1]] for r in rows]


@api.get("/events")
def events(cam: str, date: str):
    check_cam(cam)
    s, e = day_range(date)
    rows = q("SELECT id, cam, start_ts, end_ts, peak FROM events WHERE cam=? AND start_ts>=? AND start_ts<? "
             "ORDER BY start_ts", (cam, s, e))
    return [{"id": r[0], "cam": r[1], "start_ts": r[2], "end_ts": r[3], "peak": r[4]} for r in rows]


@api.get("/events/{ev_id}/thumb")
def event_thumb(ev_id: int):
    p = THUMB_DIR / f"{ev_id}.jpg"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


class RoiBody(BaseModel):
    polygons: list[list[list[float]]]   # [[[x,y],...], ...] 정규화 좌표 0~1


@api.get("/roi/{cam}")
def roi_get(cam: str):
    check_cam(cam)
    rows = q("SELECT polygons FROM roi WHERE cam=?", (cam,))
    return {"polygons": json.loads(rows[0][0]) if rows else []}


@api.put("/roi/{cam}")
def roi_put(cam: str, body: RoiBody):
    check_cam(cam)
    polys = []
    for poly in body.polygons[:20]:                      # 최대 20개 다각형
        pts = [[min(max(p[0], 0.0), 1.0), min(max(p[1], 0.0), 1.0)] for p in poly[:100] if len(p) == 2]
        if len(pts) >= 3:
            polys.append(pts)
    con = motion.db()
    con.execute("INSERT INTO roi(cam, polygons, updated) VALUES(?,?,?) "
                "ON CONFLICT(cam) DO UPDATE SET polygons=excluded.polygons, updated=excluded.updated",
                (cam, json.dumps(polys), int(time.time())))
    con.commit()
    con.close()
    motion.roi_version[cam] += 1                          # 워커 마스크 재로딩 트리거
    log("api", cam, f"ROI 저장: 다각형 {len(polys)}개")
    return {"polygons": polys}


@api.get("/rec/{cam}/{date}/{name}")
def rec_file(cam: str, date: str, name: str, request: Request):
    # mp4 Range 스트리밍 (206 Partial Content)
    check_cam(cam)
    if not DATE_RE.fullmatch(date) or not FILE_RE.fullmatch(name):
        raise HTTPException(404)
    path = REC_DIR / cam / date / name
    if not path.is_file():
        raise HTTPException(404)
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    rng = request.headers.get("range")
    if rng:
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
        if not m or (m[1] == "" and m[2] == ""):
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        if m[1] == "":                                   # bytes=-N (끝에서 N바이트)
            start = max(0, size - int(m[2]))
        else:
            start = int(m[1])
            end = min(int(m[2]), size - 1) if m[2] else size - 1
        if start > end or start >= size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        status = 206
    length = end - start + 1

    def body():
        with open(path, "rb") as f:
            f.seek(start)
            remain = length
            while remain > 0:
                chunk = f.read(min(CHUNK, remain))
                if not chunk:
                    break
                remain -= len(chunk)
                yield chunk

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(length),
               "Cache-Control": "private, max-age=3600"}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(body(), status_code=status, media_type="video/mp4", headers=headers)


app.include_router(api)
