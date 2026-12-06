<!-- 루트: 로그인 / 탭(라이브·재생·ROI) -->
<template>
  <div v-if="checking" class="center">확인 중...</div>

  <form v-else-if="!logged" class="login" @submit.prevent="login">
    <h2>NVR 로그인</h2>
    <input v-model="user" placeholder="아이디" autocomplete="username" required>
    <input v-model="pass" type="password" placeholder="비밀번호" autocomplete="current-password" required>
    <button :disabled="busy">로그인</button>
    <p class="err">{{ err }}</p>
  </form>

  <div v-else>
    <nav>
      <button v-for="t in tabs" :key="t.id" :class="{ on: tab === t.id }" @click="tab = t.id">{{ t.name }}</button>
      <span class="sp"></span>
      <button @click="logout">로그아웃</button>
    </nav>
    <main v-if="cams.length">
      <Live v-if="tab === 'live'" :cams="cams" />
      <Playback v-else-if="tab === 'play'" :cams="cams" :threshold="threshold" />
      <Roi v-else :cams="cams" />
    </main>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { api } from './api.js'
import Live from './Live.vue'
import Playback from './Playback.vue'
import Roi from './Roi.vue'

const tabs = [{ id: 'live', name: '라이브' }, { id: 'play', name: '재생' }, { id: 'roi', name: 'ROI' }]
const tab = ref('live')
const checking = ref(true)
const logged = ref(false)
const user = ref('')
const pass = ref('')
const err = ref('')
const busy = ref(false)
const cams = ref([])
const threshold = ref(1.5)

// 로그인 후 카메라 목록 로딩
async function loadCams() {
  const r = await api('/cameras')
  cams.value = r.cameras.map((c) => c.id)
  threshold.value = r.motion_threshold
}

async function login() {
  busy.value = true
  err.value = ''
  try {
    await api('/login', { method: 'POST', body: { username: user.value, password: pass.value } })
    pass.value = ''
    logged.value = true
    await loadCams()
  } catch {
    err.value = '로그인 실패'
  } finally {
    busy.value = false
  }
}

async function logout() {
  await api('/logout', { method: 'POST' }).catch(() => {})
  logged.value = false
}

// 어느 API 든 401 이면 로그인 화면으로
const onExpired = () => { logged.value = false }

onMounted(async () => {
  window.addEventListener('nvr-logout', onExpired)
  try {
    await api('/me')
    logged.value = true
    await loadCams()
  } catch { /* 미로그인 */ }
  checking.value = false
})
onUnmounted(() => window.removeEventListener('nvr-logout', onExpired))
</script>

<style>
/* 전역 스타일 (다크) */
* { box-sizing: border-box; }
body { margin: 0; background: #111; color: #ddd; font: 14px/1.4 system-ui, sans-serif; }
button, select, input { background: #222; color: #ddd; border: 1px solid #444; padding: 6px 10px; border-radius: 4px; }
button { cursor: pointer; }
button.on, button:hover { background: #2d5a88; }
nav { display: flex; gap: 6px; padding: 8px; background: #1a1a1a; border-bottom: 1px solid #333; }
nav .sp { flex: 1; }
main { padding: 8px; }
.bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
.center { padding: 40px; text-align: center; }
.login { max-width: 280px; margin: 15vh auto; display: flex; flex-direction: column; gap: 10px; }
.err { color: #e57373; min-height: 1em; }
</style>
