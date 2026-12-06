// fetch 래퍼: JSON 처리, 401 시 전역 로그아웃 이벤트 발생
export async function api(path, opts = {}) {
  const init = { credentials: 'same-origin', ...opts }
  if (opts.body && typeof opts.body !== 'string') {
    init.body = JSON.stringify(opts.body)
    init.headers = { 'Content-Type': 'application/json' }
  }
  const r = await fetch('/api' + path, init)
  if (r.status === 401) {
    window.dispatchEvent(new Event('nvr-logout'))
    throw new Error('401')
  }
  if (!r.ok) throw new Error(String(r.status))
  return r.status === 204 ? null : r.json()
}

// epoch(초) → HH:MM:SS
export const hms = (t) => new Date(t * 1000).toLocaleTimeString('ko-KR', { hour12: false })

// 오늘 날짜 YYYY-MM-DD (브라우저 로컬 시간)
export function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
