# recorder / api 공용 이미지 (ffmpeg 포함)
FROM python:3.12-slim-bookworm
# ffmpeg: 녹화/모션 디코딩, tzdata: TZ 환경변수 적용
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
# 로그 즉시 stdout 출력 (Dozzle 수집)
ENV PYTHONUNBUFFERED=1
