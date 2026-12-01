/* =========================================================
   chan's lab 랜딩 스크립트
   - experiments.json을 읽어 카드/비공개 목록/노트/통계 렌더
   - 백틱(`) 키로 터미널 이스터에그 토글
   - 의존성 없음 (바닐라 JS)
   ========================================================= */
(function () {
  'use strict';

  // 상태 코드 → 화면 라벨 매핑
  var STATUS_LABEL = { run: '운영중', beta: '베타', lab: '실험중' };
  // 미확정 값 표시용 상수
  var TODO = 'TODO';

  // 로드한 데이터를 터미널 명령에서도 재사용하기 위해 보관
  var DATA = null;

  /* ---------- 유틸 ---------- */

  // 값이 비어 있거나 TODO면 true
  function isTodo(v) {
    return v === undefined || v === null || v === '' || v === TODO;
  }

  // 요소 생성 헬퍼 (텍스트는 textContent로만 넣어 XSS 차단)
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  // URL에서 호스트만 추출 (https://er.chanlab.app → er.chanlab.app)
  function hostOf(url) {
    try { return new URL(url).host; } catch (e) { return ''; }
  }

  // http/https URL인지 검사 (javascript: 등 차단)
  function isSafeUrl(url) {
    return /^https?:\/\//i.test(url || '');
  }

  /* ---------- 렌더링 ---------- */

  // 공개 실험 카드 그리드
  function renderExperiments(list) {
    var grid = document.getElementById('expGrid');
    grid.textContent = '';

    list.forEach(function (x) {
      var linked = isSafeUrl(x.url);
      // URL이 확정된 카드만 링크(a), 아니면 div
      var card = el(linked ? 'a' : 'div', 'card');
      if (linked) {
        card.href = x.url;
        card.target = '_blank';
        card.rel = 'noopener';
      }

      // 상단: 코드 + 상태 배지
      var top = el('div', 'card-top');
      top.appendChild(el('span', 'card-code', x.code));
      var status = STATUS_LABEL[x.status] ? x.status : 'lab';
      var badge = el('span', 'badge ' + status);
      badge.appendChild(el('span', '', STATUS_LABEL[status]));
      top.appendChild(badge);
      card.appendChild(top);

      // 이름 + 설명 (설명 미정이면 안내 문구)
      card.appendChild(el('h3', '', x.name));
      card.appendChild(el('p', 'card-desc', isTodo(x.description) ? '설명 준비 중' : x.description));

      // 태그 (TODO 태그는 숨김)
      var tags = (x.tags || []).filter(function (t) { return !isTodo(t); });
      if (tags.length) {
        var ul = el('ul', 'tags');
        tags.forEach(function (t) { ul.appendChild(el('li', '', '#' + t)); });
        card.appendChild(ul);
      }

      // 하단 호스트 표기
      card.appendChild(linked
        ? el('p', 'card-host', hostOf(x.url) + ' →')
        : el('p', 'card-host off', '주소 준비 중'));

      grid.appendChild(card);
    });

    // 마지막 점선 카드
    var next = el('div', 'card card-next');
    next.appendChild(el('p', '', 'EXP-' + String(list.length + 1).padStart(3, '0')));
    next.appendChild(el('p', '', '다음 실험 준비 중'));
    grid.appendChild(next);
  }

  // 비공개 봇 목록 (링크 없음)
  function renderPrivate(list) {
    var ul = document.getElementById('privList');
    ul.textContent = '';
    list.forEach(function (b) {
      var li = el('li');
      li.appendChild(el('p', 'private-name', b.name));
      if (!isTodo(b.description)) li.appendChild(el('p', '', b.description));
      ul.appendChild(li);
    });
  }

  // 실험 노트 (최신순 정렬)
  function renderNotes(list) {
    var ol = document.getElementById('notesList');
    ol.textContent = '';
    if (!list.length) {
      var empty = el('li');
      empty.appendChild(el('span', 'empty', '아직 기록된 노트가 없습니다.'));
      ol.appendChild(empty);
      return;
    }
    list.slice().sort(function (a, b) { return String(b.date).localeCompare(String(a.date)); })
      .forEach(function (n) {
        var li = el('li');
        var t = el('time', '', n.date);
        t.setAttribute('datetime', n.date);
        li.appendChild(t);
        li.appendChild(el('p', '', n.text));
        ol.appendChild(li);
      });
  }

  // 히어로 통계 (공개/비공개 수)
  function renderStats(d) {
    document.getElementById('statPublic').textContent = d.experiments.length;
    document.getElementById('statPrivate').textContent = d.private.length;
  }

  // 메일 버튼: 이메일 확정 시 mailto, 미정이면 비활성 버튼으로 교체
  function renderMail(contact) {
    var a = document.getElementById('mailBtn');
    var email = contact && contact.email;
    if (!isTodo(email) && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      a.href = 'mailto:' + email;
      return;
    }
    var b = el('button', a.className, '메일 준비 중');
    b.type = 'button';
    b.disabled = true;
    b.id = 'mailBtn';
    a.replaceWith(b);
  }

  // JSON 로드 후 전체 렌더
  function load() {
    fetch('experiments.json', { cache: 'no-cache' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (d) {
        // 배열 누락 방어
        d.experiments = d.experiments || [];
        d.private = d.private || [];
        d.notes = d.notes || [];
        DATA = d;
        renderStats(d);
        renderExperiments(d.experiments);
        renderPrivate(d.private);
        renderNotes(d.notes);
        renderMail(d.contact);
      })
      .catch(function (e) {
        // 실패 시 그리드에 오류 표시
        document.getElementById('expGrid').textContent = '';
        document.getElementById('expGrid').appendChild(
          el('p', 'loading mono', 'experiments.json 로드 실패: ' + e.message));
      });
  }

  /* ---------- 이스터에그 터미널 ---------- */

  var term = document.getElementById('term');
  var out = document.getElementById('termOut');
  var input = document.getElementById('termInput');
  var lastFocus = null; // 닫을 때 포커스 복귀용

  // 출력 한 줄 추가
  function print(text) {
    out.appendChild(el('div', '', text));
    out.scrollTop = out.scrollHeight;
  }

  function openTerm() {
    lastFocus = document.activeElement;
    term.hidden = false;
    if (!out.childNodes.length) print("chan's lab terminal. 'help'를 입력하세요.");
    input.focus();
  }

  function closeTerm() {
    term.hidden = true;
    input.value = '';
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  // 명령 처리
  var COMMANDS = {
    help: function () {
      print('help    명령 목록\nls      실험 목록\nwhoami  나는 누구\nclear   화면 지우기\nexit    닫기');
    },
    ls: function () {
      if (!DATA) { print('experiments.json 로딩 중…'); return; }
      DATA.experiments.forEach(function (x) {
        var host = isSafeUrl(x.url) ? hostOf(x.url) : '(준비 중)';
        print(x.code + '  ' + (STATUS_LABEL[x.status] || '실험중') + '  ' + x.name + '  ' + host);
      });
      DATA.private.forEach(function (b) { print('PRIVATE  ' + b.name); });
    },
    whoami: function () {
      print('chan — 일상의 불편을 코드로 실험하는 개발자');
    },
    clear: function () { out.textContent = ''; },
    exit: function () { closeTerm(); }
  };

  document.getElementById('termForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var cmd = input.value.trim();
    input.value = '';
    if (!cmd) return;
    print('$ ' + cmd);
    var fn = COMMANDS[cmd.toLowerCase()];
    if (fn) fn(); else print('command not found: ' + cmd + " ('help' 참고)");
  });

  document.getElementById('termClose').addEventListener('click', closeTerm);

  // 배경 클릭 시 닫기
  term.addEventListener('click', function (e) { if (e.target === term) closeTerm(); });

  // 전역 키 처리
  document.addEventListener('keydown', function (e) {
    // ESC: 열린 터미널 닫기
    if (e.key === 'Escape' && !term.hidden) { closeTerm(); return; }
    if (e.key !== '`') return;
    // input/textarea/편집 가능 요소에 포커스 중이면 무시 (터미널 입력창 포함)
    var t = e.target;
    var tag = t && t.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || (t && t.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    if (term.hidden) openTerm(); else closeTerm();
  });

  load();
})();
