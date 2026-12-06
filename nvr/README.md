# 웹 NVR (Synology DS918+ / Docker)

## 실행 절차

1. **카메라 준비**: 각 C400G 에 고정 IP 지정, RTSP 접속 확인
   `ffplay rtsp://admin:PW@IP:554/onvif1` 또는 VLC

2. **폴더 생성** (SSH 또는 File Station)
   ```sh
   sudo mkdir -p /volume1/docker/nvr /volume1/nvr/rec /volume1/nvr/data
   ```
   이 저장소의 `nvr/` 내용을 `/volume1/docker/nvr` 에 복사

3. **설정**
   ```sh
   cd /volume1/docker/nvr
   cp .env.example .env
   openssl rand -hex 32      # 출력값을 .env 의 SECRET_KEY 에 입력
   vi .env                   # CAMERAS, CAM_PASS, NVR_PASS, REC_PATH, DATA_PATH, BOT_TOKEN, CHAT_ID
   ```

4. **빌드/실행** (첫 빌드 수 분 소요)
   ```sh
   sudo docker compose up -d --build
   # 구버전 DSM: sudo docker-compose up -d --build
   ```
   또는 Container Manager → 프로젝트 → 생성 → 경로 `/volume1/docker/nvr` 선택

5. **확인**
   ```sh
   sudo docker compose ps
   sudo docker compose logs -f --tail=50
   ls /volume1/nvr/rec/cam1/$(date +%Y%m%d)/   # 1~2분 후 mp4 생성
   ```

6. **접속**: `http://NAS_IP:8080` (WEB_PORT) → .env 의 NVR_USER / NVR_PASS 로 로그인
   - ROI 탭에서 카메라별 감지 영역 지정 후 저장 (미지정 = 전체 화면)

7. **업데이트 / 중지**
   ```sh
   sudo docker compose up -d --build   # 코드·.env 변경 반영
   sudo docker compose down            # 중지
   ```

8. **로그**: Dozzle 에서 `nvr-go2rtc`, `nvr-recorder`, `nvr-api`, `nvr-web` 컨테이너 선택
