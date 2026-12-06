<!-- ROI 편집: 스냅샷 위에 다각형(정규화 좌표) 그리기 → 저장 시 모션 워커 즉시 반영 -->
<template>
  <div class="bar">
    <select v-model="cam">
      <option v-for="c in cams" :key="c" :value="c">{{ c }}</option>
    </select>
    <button @click="closePoly" :disabled="cur.length < 3">다각형 닫기</button>
    <button @click="cur.pop()" :disabled="!cur.length">점 취소</button>
    <button @click="clearAll">전체 삭제</button>
    <button @click="reloadSnap">스냅샷 갱신</button>
    <button class="save" @click="save">저장</button>
    <span class="msg">{{ msg }}</span>
  </div>
  <p class="hint">클릭으로 꼭짓점 추가 → '다각형 닫기'. 다각형 내부만 감지, 다각형이 없으면 전체 화면 감지.</p>

  <div class="stage">
    <img :src="snap" alt="snapshot" draggable="false">
    <svg viewBox="0 0 1 1" preserveAspectRatio="none" @click="addPoint">
      <polygon v-for="(p, i) in polys" :key="i" :points="pts(p)" class="done" @click.stop="removePoly(i)" />
      <polyline v-if="cur.length" :points="pts(cur)" class="cur" />
      <circle v-for="(p, i) in cur" :key="'c' + i" :cx="p[0]" :cy="p[1]" r="0.006" class="dot" />
    </svg>
  </div>
  <p class="hint">저장된 다각형을 클릭하면 삭제됩니다.</p>
</template>

<script setup>
import { ref, watch, onMounted } from 'vue'
import { api } from './api.js'

const props = defineProps({ cams: Array })
const cam = ref(props.cams[0])
const polys = ref([])   // 확정 다각형 [[[x,y],...]]
const cur = ref([])     // 작성 중 꼭짓점
const snap = ref('')
const msg = ref('')

const pts = (arr) => arr.map((p) => `${p[0]},${p[1]}`).join(' ')

function reloadSnap() {
  // go2rtc 스냅샷 (캐시 회피용 t 파라미터)
  snap.value = `/go2rtc/api/frame.jpeg?src=${encodeURIComponent(cam.value)}&t=${Date.now()}`
}

async function load() {
  cur.value = []
  msg.value = ''
  reloadSnap()
  polys.value = (await api(`/roi/${cam.value}`)).polygons
}

// 클릭 좌표 → 0~1 정규화
function addPoint(ev) {
  const r = ev.currentTarget.getBoundingClientRect()
  const x = +((ev.clientX - r.left) / r.width).toFixed(4)
  const y = +((ev.clientY - r.top) / r.height).toFixed(4)
  cur.value.push([x, y])
}

function closePoly() {
  polys.value.push(cur.value)
  cur.value = []
}

function removePoly(i) {
  if (confirm('이 다각형을 삭제할까요?')) polys.value.splice(i, 1)
}

function clearAll() {
  polys.value = []
  cur.value = []
}

async function save() {
  try {
    if (cur.value.length >= 3) closePoly()
    const r = await api(`/roi/${cam.value}`, { method: 'PUT', body: { polygons: polys.value } })
    polys.value = r.polygons
    msg.value = `저장 완료 (${r.polygons.length}개)`
  } catch (e) {
    msg.value = '저장 실패: ' + e.message
  }
}

watch(cam, load)
onMounted(load)
</script>

<style scoped>
.stage { position: relative; max-width: 1280px; aspect-ratio: 16 / 9; background: #000; user-select: none; }
.stage img, .stage svg { position: absolute; inset: 0; width: 100%; height: 100%; }
.stage svg { cursor: crosshair; }
.done { fill: rgba(76, 175, 80, 0.3); stroke: #4caf50; stroke-width: 0.003; cursor: pointer; }
.cur { fill: rgba(255, 193, 7, 0.2); stroke: #ffc107; stroke-width: 0.003; }
.dot { fill: #ffc107; }
.hint { color: #888; font-size: 12px; margin: 4px 0; }
.msg { color: #8bc34a; }
.save { background: #2e7d32; }
</style>
