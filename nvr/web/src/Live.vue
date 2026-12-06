<!-- 라이브: go2rtc video-stream.js (MSE), 1/4 분할 -->
<template>
  <div class="bar">
    <button :class="{ on: layout === 1 }" @click="layout = 1">1분할</button>
    <button :class="{ on: layout === 4 }" @click="layout = 4">4분할</button>
    <select v-if="layout === 1" v-model="single">
      <option v-for="c in cams" :key="c" :value="c">{{ c }}</option>
    </select>
    <span class="hint">4분할에서 더블클릭 → 1분할</span>
  </div>
  <div v-if="err" class="err">{{ err }}</div>
  <div v-else-if="ready" :class="['grid', layout === 1 ? 'g1' : 'g4']">
    <!-- key 에 레이아웃 포함 → 전환 시 플레이어 재생성 -->
    <div v-for="c in shown" :key="c + '-' + layout" class="cell" :ref="(el) => mount(el, c)" @dblclick="zoom(c)">
      <span class="label">{{ c }}</span>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'

const props = defineProps({ cams: Array })
const layout = ref(props.cams.length > 1 ? 4 : 1)
const single = ref(props.cams[0])
const ready = ref(false)
const err = ref('')

// 표시할 카메라 (4분할은 최대 4대)
const shown = computed(() => (layout.value === 1 ? [single.value] : props.cams.slice(0, 4)))

onMounted(async () => {
  try {
    // go2rtc 내장 웹컴포넌트 로딩 (nginx 인증 프록시 경유)
    // 변수로 지정해야 빌드 시 번들 대상에서 제외됨 (런타임에 서버에서 로딩)
    const url = '/go2rtc/video-stream.js'
    await import(/* @vite-ignore */ url)
    ready.value = true
  } catch {
    err.value = 'go2rtc video-stream.js 로딩 실패 (go2rtc 컨테이너 확인)'
  }
})

// 셀 DOM 에 <video-stream> 생성 (1회만)
function mount(el, cam) {
  if (!el || el.querySelector('video-stream')) return
  const vs = document.createElement('video-stream')
  vs.mode = 'mse'   // WebRTC 미사용
  vs.src = new URL(`/go2rtc/api/ws?src=${encodeURIComponent(cam)}`, location.href).href
  el.prepend(vs)
}

function zoom(cam) {
  single.value = cam
  layout.value = 1
}
</script>

<style scoped>
.grid { display: grid; gap: 4px; }
.g1 { grid-template-columns: 1fr; max-width: 1600px; }
.g4 { grid-template-columns: 1fr 1fr; }
.cell { position: relative; aspect-ratio: 16 / 9; background: #000; overflow: hidden; }
.cell :deep(video-stream) { display: block; width: 100%; height: 100%; }
.label { position: absolute; left: 6px; top: 4px; background: #0008; padding: 1px 6px; border-radius: 3px; pointer-events: none; }
.hint { color: #888; font-size: 12px; }
@media (max-width: 700px) { .g4 { grid-template-columns: 1fr; } }
</style>
