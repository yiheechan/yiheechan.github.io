#!/bin/sh
# .env 의 CAMERAS("이름=IP,이름=IP")를 읽어 go2rtc 설정 파일을 생성하고 실행한다
set -e
CFG=/tmp/go2rtc.yaml

{
  echo "api:"
  # API/웹은 로컬에만 노출 (외부 접근은 nginx 인증 프록시 경유)
  echo "  listen: \"127.0.0.1:1984\""
  # nginx 프록시 경유 WebSocket 의 Origin 검사 통과용 (로컬 바인딩이므로 안전)
  echo "  origin: \"*\""
  echo "rtsp:"
  echo "  listen: \"${RTSP_LISTEN:-127.0.0.1:8554}\""
  echo "webrtc:"
  # WebRTC 미사용 (MSE 전용)
  echo "  listen: \"\""
  echo "streams:"
  IFS=','
  for item in $CAMERAS; do
    # 앞뒤 공백 제거
    item=$(echo "$item" | tr -d ' ')
    [ -z "$item" ] && continue
    name="${item%%=*}"
    val="${item#*=}"
    case "$val" in
      *://*) url="$val" ;;                                         # 전체 URL 지정
      *)     url="rtsp://${CAM_USER}:${CAM_PASS}@${val}:554/onvif1" ;; # C400G 기본 경로
    esac
    # backchannel=0: 양방향 오디오 협상 비활성 (일부 카메라 접속 실패 방지)
    echo "  ${name}: \"${url}#backchannel=0\""
  done
} > "$CFG"

echo "[go2rtc] 설정 생성 완료: 카메라 $(grep -c 'rtsp://' "$CFG")대"
exec go2rtc -config "$CFG"
