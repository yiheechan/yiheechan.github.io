<!-- 재생: 날짜 타임라인(녹화/점수/이벤트), 클릭 시크, 모션만 연속재생, 이벤트 목록 -->
<template>
  <div class="bar">
    <select v-model="cam">
      <option v-for="c in cams" :key="c" :value="c">{{ c }}</option>
    </select>
    <input type="date" v-model="date">
    <label><input type="checkbox" v-model="motionOnly"> 모션만 연속재생</label>
    <button @click="load">새로고침</button>
    <span class="now">{{ playhead ? hms(playhead) : '--:--:--' }}</span>
    <span class="status">{{ status }}</span>
  </div>

  <video ref="video" class="video" controls muted playsinline
         @timeupdate="onTime" @ended="onEnded" @error="onError"></video>

  <!-- 타임라인: 1행 녹화(회색), 2행 점수 히트바, 3행 이벤트(빨강), 하단 시각 눈금 -->
  <div class="tl-wrap">
    <canvas ref="canvas" class="tl" @click="onClick" @mousemove="onHover" @mouseleave="hover = ''"></canvas>
    <span class="hover" v-if="hover">{{ hover }}</span>
  </div>
  <div class="legend">
    <span><i style="background:#777"></i>녹화</span>
    <span><i style="background:#ffaa00"></i>모션 점수</span>
    <span><i style="background:#e53935"></i>이벤트</span>
    <span>세그먼트 {{ segments.length }}개 · 이벤트 {{ events.length }}건</span>
  </div>

  <div class="events">
    <div v-for="e in eventsDesc" :key="e.id" class="ev" :class="{ cur: curEvent === e.id }" @click="playEvent(e)">
      <img :src="`/api/events/${e.id}/thumb`" loading="lazy" alt="" @error="(ev) => (ev.target.style.visibility = 'hidden')">
      <div>{{ hms(e.start_ts) }} · {{ e.end_ts ? (e.end_ts - e.start_ts) + '초' : '진행중' }} · {{ e.peak.toFixed(1) }}%</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { api, hms, today } from './api.js'

const props = defineProps({ cams: Array, threshold: Number })
const PRE = 3    // 이벤트 앞 여유(초)
const POST = 3   // 이벤트 뒤 여유(초)

const cam = ref(props.cams[0])
const date = ref(today())
const motionOnly = ref(false)
const segments = ref([])   // [{name, start, end}]
const scores = ref([])     // [[ts, score]] (60초 버킷 최대값)
const events = ref([])     // [{id, start_ts, end_ts, peak}]
const playhead = ref(0)    // 현재 재생 절대시각(epoch)
const status = ref('')
const hover = ref('')
const curEvent = ref(null)
const video = ref(null)
const canvas = ref(null)
let curSeg = null          // 현재 재생 중 세그먼트
let busy = false           // 시크 진행 중 재진입 방지
let timer = null

const ymd = computed(() => date.value.replaceAll('-', ''))
const dayStart = computed(() => new Date(date.value + 'T00:00:00').getTime() / 1000)
const eventsDesc = computed(() => [...events.value].reverse())

// 이벤트 구간(앞뒤 여유 포함)을 겹치면 병합 → 모션 연속재생 구간
const windows = computed(() => {
  const out = []
  for (const e of events.value) {
    const s = e.start_ts - PRE
    const en = (e.end_ts ?? Date.now() / 1000) + POST
    const last = out[out.length - 1]
    if (last && s <= last.e) last.e = Math.max(last.e, en)
    else out.push({ s, e: en })
  }
  return out
})

// 데이터 로딩
async function load() {
  try {
    const qs = `cam=${cam.value}&date=${ymd.value}`
    const [sg, sc, ev] = await Promise.all([
      api(`/segments?${qs}`), api(`/scores?${qs}&bucket=60`), api(`/events?${qs}`),
    ])
    segments.value = sg
    scores.value = sc
    events.value = ev
    status.value = sg.length ? '' : '녹화 없음'
  } catch (e) {
    status.value = '조회 실패: ' + e.message
  }
  draw()
}

// 카메라/날짜 변경 시 재생 중지 후 재로딩
watch([cam, date], () => {
  curSeg = null
  playhead.value = 0
  curEvent.value = null
  video.value.removeAttribute('src')
  video.value.load()
  load()
})

// 모션만 재생 켜면 현재 위치 이후 첫 이벤트부터
watch(motionOnly, (on) => {
  if (!on) return
  const w = windows.value.find((w) => w.e > (playhead.value || 0)) || windows.value[0]
  if (w) playAt(Math.max(w.s, playhead.value || 0))
  else status.value = '이벤트 없음'
})

// 절대시각 t 재생: t 를 포함하는 마지막 세그먼트, 없으면 이후 첫 세그먼트
function playAt(t) {
  const segs = segments.value
  let seg = null
  for (let i = segs.length - 1; i >= 0; i--) {
    if (t >= segs[i].start && t < segs[i].end) { seg = segs[i]; break }
  }
  if (!seg) {
    seg = segs.find((s) => s.start > t)
    t = seg ? seg.start : t
  }
  if (!seg) { status.value = '해당 시각 이후 녹화 없음'; return }
  playSeg(seg, t - seg.start)
}

// 세그먼트 로딩 후 offset(초) 위치에서 재생
async function playSeg(seg, offset) {
  const v = video.value
  busy = true
  curSeg = seg
  status.value = ''
  const url = `/api/rec/${cam.value}/${ymd.value}/${seg.name}`
  try {
    if (!v.src.endsWith(url)) {
      v.src = url
      await new Promise((res, rej) => {
        const ok = () => { clean(); res() }
        const ng = () => { clean(); rej(new Error('load')) }
        const clean = () => { v.removeEventListener('loadedmetadata', ok); v.removeEventListener('error', ng) }
        v.addEventListener('loadedmetadata', ok)
        v.addEventListener('error', ng)
      })
    }
    v.currentTime = Math.max(0, offset)
    playhead.value = seg.start + Math.max(0, offset)
    await v.play().catch(() => {})
  } catch {
    // 손상 파일(비정상 종료로 moov 없음 등) → 다음 세그먼트
    status.value = `${seg.name} 재생 불가 → 다음`
    busy = false
    return nextSeg()
  }
  busy = false
  draw()
}

function nextSeg() {
  const i = segments.value.indexOf(curSeg)
  const nx = segments.value[i + 1]
  if (nx) playSeg(nx, 0)
  else status.value = '마지막 세그먼트'
}

// 재생 위치 갱신 + 모션 연속재생 시 구간 밖이면 다음 이벤트로 점프
function onTime() {
  if (!curSeg || busy) return
  const t = curSeg.start + video.value.currentTime
  playhead.value = t
  const w = windows.value.find((w) => t >= w.s && t <= w.e)
  const ev = w && events.value.find((e) => t >= e.start_ts - PRE && t <= (e.end_ts ?? 1e12) + POST)
  curEvent.value = ev ? ev.id : null
  if (motionOnly.value && !w) {
    const nx = windows.value.find((x) => x.s > t)
    if (nx) playAt(nx.s)
    else { video.value.pause(); status.value = '모션 재생 완료' }
    return
  }
  draw()
}

function onEnded() {
  if (!busy) nextSeg()
}

function onError() {
  // playSeg 의 로딩 대기 중 오류는 그쪽에서 처리
  if (!busy && curSeg) nextSeg()
}

function playEvent(e) {
  playAt(e.start_ts - PRE)
}

// 캔버스 x → 절대시각
function xToTime(ev) {
  const r = canvas.value.getBoundingClientRect()
  return dayStart.value + ((ev.clientX - r.left) / r.width) * 86400
}

function onClick(ev) {
  playAt(xToTime(ev))
}

function onHover(ev) {
  hover.value = hms(xToTime(ev))
}

// 타임라인 그리기 (24시간 = 캔버스 전체 폭)
function draw() {
  const c = canvas.value
  if (!c) return
  const w = c.clientWidth
  const h = 64
  const dpr = window.devicePixelRatio || 1
  if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = h * dpr }
  const g = c.getContext('2d')
  g.setTransform(dpr, 0, 0, dpr, 0, 0)
  g.clearRect(0, 0, w, h)
  const X = (t) => ((t - dayStart.value) / 86400) * w
  const minW = w / 1440   // 1분 폭

  g.fillStyle = '#222'
  g.fillRect(0, 0, w, 50)
  // 1행: 녹화 구간
  g.fillStyle = '#777'
  for (const s of segments.value) g.fillRect(X(s.start), 2, Math.max(1, X(s.end) - X(s.start)), 14)
  // 2행: 점수 히트바 (임계값 2배에서 최대 밝기)
  const scale = (props.threshold || 1.5) * 2
  for (const [t, sc] of scores.value) {
    const a = Math.min(1, sc / scale)
    g.fillStyle = `rgba(255,170,0,${(0.1 + 0.9 * a).toFixed(2)})`
    g.fillRect(X(t), 18, Math.max(1, minW), 14)
  }
  // 3행: 이벤트
  g.fillStyle = '#e53935'
  for (const e of events.value) {
    const end = e.end_ts ?? Date.now() / 1000
    g.fillRect(X(e.start_ts), 34, Math.max(2, X(end) - X(e.start_ts)), 14)
  }
  // 시각 눈금 (2시간 간격)
  g.fillStyle = '#999'
  g.font = '10px sans-serif'
  for (let hh = 0; hh <= 24; hh += 2) {
    const x = (hh / 24) * w
    g.fillRect(x, 50, 1, 4)
    if (hh < 24) g.fillText(String(hh).padStart(2, '0'), x + 2, 63)
  }
  // 재생 위치
  if (playhead.value) {
    g.fillStyle = '#42a5f5'
    g.fillRect(X(playhead.value) - 1, 0, 2, 50)
  }
}

onMounted(async () => {
  await nextTick()
  load()
  window.addEventListener('resize', draw)
  // 오늘 날짜면 60초마다 목록 갱신
  timer = setInterval(() => { if (date.value === today()) load() }, 60000)
})
onUnmounted(() => {
  window.removeEventListener('resize', draw)
  clearInterval(timer)
})
</script>

<style scoped>
.video { width: 100%; max-height: 62vh; background: #000; display: block; }
.tl-wrap { position: relative; margin-top: 6px; }
.tl { width: 100%; height: 64px; display: block; cursor: pointer; }
.hover { position: absolute; right: 4px; top: -18px; font-size: 12px; color: #aaa; }
.legend { display: flex; gap: 14px; font-size: 12px; color: #999; margin: 4px 0 10px; }
.legend i { display: inline-block; width: 10px; height: 10px; margin-right: 4px; vertical-align: middle; }
.now { font-variant-numeric: tabular-nums; font-weight: 600; }
.status { color: #e5a573; }
.events { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px; }
.ev { background: #1c1c1c; border: 1px solid #333; border-radius: 4px; cursor: pointer; font-size: 12px; padding: 4px; }
.ev.cur { border-color: #e53935; }
.ev img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; background: #000; display: block; margin-bottom: 4px; }
</style>
