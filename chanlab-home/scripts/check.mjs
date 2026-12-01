// =========================================================
// chanlab-home 정적 검사 스크립트 (의존성 없음, Node 18+)
// 실행: node scripts/check.mjs   (chanlab-home 디렉터리 기준)
// 1) experiments.json 스키마 검사 (필수 필드 누락, status 값)
// 2) index.html 의 a[href] 중 빈 값 / "#" 단독 검사
// 3) TODO 개수 출력
// 실패 항목이 있으면 exit code 1
// =========================================================
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 스크립트 위치 기준으로 사이트 루트 계산 (scripts/ 의 상위)
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const errors = [];   // 실패 목록
const todos = [];    // TODO 위치 목록

// ---------- 1) JSON 스키마 ----------
const STATUS = ['run', 'beta', 'lab'];
const EXP_FIELDS = ['code', 'name', 'description', 'status', 'tags', 'url'];

let data;
try {
  data = JSON.parse(readFileSync(join(ROOT, 'experiments.json'), 'utf8'));
} catch (e) {
  console.error('[FAIL] experiments.json 파싱 실패:', e.message);
  process.exit(1);
}

// 최상위 구조 검사
for (const k of ['experiments', 'private', 'notes']) {
  if (!Array.isArray(data[k])) errors.push(`최상위 "${k}" 배열 누락`);
}
if (!data.contact || typeof data.contact.email !== 'string') errors.push('contact.email 누락');

// 실험 항목 검사
const codes = new Set();
(data.experiments || []).forEach((x, i) => {
  const at = `experiments[${i}]${x.code ? ' ' + x.code : ''}`;
  for (const f of EXP_FIELDS) {
    if (!(f in x)) errors.push(`${at}: 필드 "${f}" 누락`);
  }
  if (!STATUS.includes(x.status)) errors.push(`${at}: status "${x.status}" 는 run/beta/lab 중 하나여야 함`);
  if ('tags' in x && !Array.isArray(x.tags)) errors.push(`${at}: tags 는 배열이어야 함`);
  if (x.url && x.url !== 'TODO' && !/^https:\/\//.test(x.url)) errors.push(`${at}: url 은 https:// 로 시작해야 함`);
  if (codes.has(x.code)) errors.push(`${at}: code 중복`);
  codes.add(x.code);
  // todo 배열: 값은 있으나 미확정인 필드 (예: status 기본값 lab)
  (x.todo || []).forEach((f) => todos.push(`experiments.json ${x.code}.${f} (미확정 기본값: ${JSON.stringify(x[f])})`));
});

// 비공개 봇 검사
(data.private || []).forEach((b, i) => {
  if (!b.name) errors.push(`private[${i}]: name 누락`);
  if (b.url) errors.push(`private[${i}]: 비공개 봇에 url 금지`);
});

// 노트 검사
(data.notes || []).forEach((n, i) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(n.date || '')) errors.push(`notes[${i}]: date 는 YYYY-MM-DD`);
  if (!n.text) errors.push(`notes[${i}]: text 누락`);
});

// JSON 전체에서 "TODO" 문자열 값 수집 (경로 포함)
(function walk(v, path) {
  if (v === 'TODO') todos.push(`experiments.json ${path}`);
  else if (Array.isArray(v)) v.forEach((c, i) => walk(c, `${path}[${i}]`));
  else if (v && typeof v === 'object') for (const k of Object.keys(v)) walk(v[k], path ? `${path}.${k}` : k);
})(data, '');

// ---------- 2) index.html a[href] ----------
const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
// HTML 주석 제거 후 <a ...> 태그만 추출
const noComment = html.replace(/<!--[\s\S]*?-->/g, '');
const anchors = noComment.match(/<a\b[^>]*>/gi) || [];
anchors.forEach((tag) => {
  const m = tag.match(/\shref\s*=\s*("([^"]*)"|'([^']*)')/i);
  if (!m) { errors.push(`index.html: href 없는 <a>: ${tag}`); return; }
  const href = (m[2] ?? m[3] ?? '').trim();
  if (href === '' || href === '#') errors.push(`index.html: 잘못된 href="${href}": ${tag}`);
  // 같은 페이지 앵커는 대상 id 존재 확인
  if (href.length > 1 && href.startsWith('#') && !new RegExp(`\\sid="${href.slice(1)}"`).test(noComment)) {
    errors.push(`index.html: 앵커 대상 없음 ${href}`);
  }
});

// index.html 화면 텍스트 내 TODO
(noComment.match(/>[^<]*\bTODO\b[^<]*</g) || []).forEach((s) => todos.push(`index.html 텍스트 ${s.slice(1, -1).trim()}`));

// ---------- 결과 출력 ----------
console.log(`experiments: ${data.experiments.length}, private: ${data.private.length}, notes: ${data.notes.length}`);
console.log(`a[href] 검사: ${anchors.length}개`);
console.log(`TODO: ${todos.length}개`);
todos.forEach((t) => console.log('  - ' + t));
if (errors.length) {
  console.log(`\n[FAIL] ${errors.length}건`);
  errors.forEach((e) => console.log('  x ' + e));
  process.exit(1);
}
console.log('\n[PASS] 스키마·링크 검사 통과');
