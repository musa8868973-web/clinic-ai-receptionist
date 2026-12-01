(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const els = {
    app: $('app'), messages: $('messages'), input: $('input'), send: $('sendBtn'), form: $('composer'),
    counter: $('counter'), chips: $('chips'), subtitle: $('subtitle'),
    pill: $('statusPill'), pillText: $('statusText'), toasts: $('toasts'),
  };
  const MAX = 1000;
  const GREETING = "Assalam o Alaikum! Main Shifa hoon. Appointment book karni hai ya clinic ke bare mein kuch poochna hai? 😊";

  // ---- session id: 8–64 alphanumeric ----
  const newSid = () => {
    const a = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return Array.from(a, (b) => b.toString(16).padStart(2, '0')).join('');
  };
  let sid;
  try { sid = sessionStorage.getItem('sid'); } catch (_) {}
  if (!sid || !/^[A-Za-z0-9]{8,64}$/.test(sid)) {
    sid = newSid();
    try { sessionStorage.setItem('sid', sid); } catch (_) {}
  }

  let busy = false;
  let lastText = '';

  // ---- helpers ----
  const clock = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const scrollDown = () => els.messages.scrollTo({ top: els.messages.scrollHeight });

  function toast(text, isErr) {
    const t = document.createElement('div');
    t.className = 'toast' + (isErr ? ' err' : '');
    t.textContent = text;
    els.toasts.appendChild(t);
    setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 320); }, 3200);
  }

  function addMsg(text, who, opts = {}) {
    const d = document.createElement('div');
    d.className = 'msg ' + who + (opts.error ? ' error' : '');
    d.appendChild(document.createTextNode(text));
    const tm = document.createElement('time');
    tm.textContent = clock();
    d.appendChild(tm);
    if (opts.retry) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'retry'; b.textContent = 'Try again';
      b.addEventListener('click', () => { d.remove(); send(lastText, true); });
      d.appendChild(b);
    }
    els.messages.appendChild(d);
    scrollDown();
    return d;
  }

  function showTyping() {
    const t = document.createElement('div');
    t.className = 'typing'; t.id = 'typing';
    t.setAttribute('aria-label', 'Shifa is typing');
    t.innerHTML = '<span></span><span></span><span></span>';
    els.messages.appendChild(t); scrollDown();
  }
  const hideTyping = () => { const t = $('typing'); if (t) t.remove(); };

  function setBusy(v) {
    busy = v;
    els.subtitle.textContent = v ? 'Shifa is typing…' : 'Usually replies in a few seconds';
    els.subtitle.classList.toggle('busy', v);
    syncSend();
  }
  const syncSend = () => { els.send.disabled = busy || !els.input.value.trim(); };

  // ---- modals ----
  let lastFocus = null;
  function openModal(id) {
    const m = $(id);
    lastFocus = document.activeElement;
    m.classList.add('open'); m.setAttribute('aria-hidden', 'false');
    setTimeout(() => { const f = m.querySelector('input,button.lang,button.topic,.cta'); if (f) f.focus(); }, 60);
  }
  function closeModal(m) {
    m.classList.remove('open'); m.setAttribute('aria-hidden', 'true');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  document.querySelectorAll('.modal').forEach((m) => {
    m.addEventListener('mousedown', (e) => { if (e.target === m) closeModal(m); });
    m.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => closeModal(m)));
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') document.querySelectorAll('.modal.open').forEach(closeModal);
  });

  // ---- chat API ----
  async function send(text, isRetry) {
    text = (text || '').trim().slice(0, MAX);
    if (!text || busy) return;
    lastText = text;
    if (!isRetry) addMsg(text, 'user');
    els.chips.classList.add('hide');
    setBusy(true); showTyping();
    const ctl = new AbortController();
    const to = setTimeout(() => ctl.abort(), 45000);
    try {
      const res = await fetch('/api/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sid, message: text }), signal: ctl.signal,
      });
      if (res.status === 429) throw new Error('Bohat zyada messages — ek minute ruk kar dobara try karein.');
      if (!res.ok) throw new Error('Server se jawab nahi mila (' + res.status + ').');
      const data = await res.json();
      hideTyping();
      await new Promise((r) => setTimeout(r, 250));
      addMsg(data.reply || '…', 'bot');
    } catch (err) {
      hideTyping();
      const msg = err.name === 'AbortError' ? 'Request time out ho gayi. Dobara try karein.' : (err.message || 'Connection error.');
      addMsg(msg, 'bot', { error: true, retry: true });
      toast('Message send nahi ho saka', true);
      setStatus('offline');
    } finally {
      clearTimeout(to); setBusy(false); els.input.focus({ preventScroll: true });
    }
  }

  // ---- composer ----
  function autosize() {
    els.input.style.height = 'auto';
    els.input.style.height = Math.min(els.input.scrollHeight, 140) + 'px';
  }
  els.input.addEventListener('input', () => {
    autosize(); syncSend();
    const n = els.input.value.length;
    els.counter.textContent = n + '/' + MAX;
    els.counter.classList.toggle('show', n > 700);
    els.counter.classList.toggle('warn', n > 950);
  });
  els.input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); els.form.requestSubmit(); }
  });
  els.form.addEventListener('submit', (e) => {
    e.preventDefault();
    const v = els.input.value;
    els.input.value = ''; autosize(); syncSend(); els.counter.classList.remove('show');
    send(v);
  });
  els.chips.addEventListener('click', (e) => {
    const c = e.target.closest('.chip'); if (c) send(c.dataset.msg);
  });

  // ---- welcome / info / book / reset ----
  $('welcomeModal').addEventListener('click', (e) => {
    const b = e.target.closest('[data-start]');
    if (b) { closeModal($('welcomeModal')); setTimeout(() => send(b.dataset.start), 250); }
  });
  $('infoBtn').addEventListener('click', () => openModal('infoModal'));
  $('infoModal').addEventListener('click', (e) => {
    const t = e.target.closest('[data-ask]');
    if (t) { closeModal($('infoModal')); setTimeout(() => send(t.dataset.ask), 250); }
  });

  const dateEl = $('bDate');
  const timeEl = $('bTime');
  const todayStr = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };

  // ---- Desktop-only fixed-center wheel time picker ----
  const desktopWheelMQ = window.matchMedia('(min-width: 721px) and (pointer: fine)');
  const timeWrap = $('timeWrap');
  const timeTrigger = $('timeTrigger');
  const timeTriggerText = $('timeTriggerText');
  const timeWheelPop = $('timeWheelPop');
  const wheelHour = $('wheelHour');
  const wheelMin = $('wheelMin');
  const WHEEL_ITEM_H = 38;
  let selHour = 9, selMin = 0;

  function buildWheelCol(col, count, onPick) {
    col.replaceChildren();
    for (let i = 0; i < count; i++) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'wheel-item';
      btn.setAttribute('role', 'option');
      btn.dataset.val = String(i).padStart(2, '0');
      btn.textContent = btn.dataset.val;
      btn.addEventListener('click', () => {
        col.scrollTo({ top: i * WHEEL_ITEM_H, behavior: 'smooth' });
        onPick(i);
      });
      col.appendChild(btn);
    }
  }

  function markWheelCol(col, idx) {
    Array.from(col.children).forEach((el, i) => {
      el.classList.toggle('active', i === idx);
      el.setAttribute('aria-selected', i === idx ? 'true' : 'false');
    });
  }

  function commitWheelTime() {
    const val = String(selHour).padStart(2, '0') + ':' + String(selMin).padStart(2, '0');
    timeEl.value = val;
    timeEl.classList.remove('bad');
    timeTriggerText.textContent = val;
    timeTriggerText.classList.remove('placeholder');
  }

  function syncWheelMode() {
    const active = desktopWheelMQ.matches;
    timeWrap.classList.toggle('wheel-active', active);
    if (!active) timeWheelPop.hidden = true;
  }

  function openWheelPop() {
    if (!desktopWheelMQ.matches) return;
    if (timeEl.value && /^\d{2}:\d{2}$/.test(timeEl.value)) {
      const [h, m] = timeEl.value.split(':').map(Number);
      selHour = h; selMin = m;
    }
    timeWheelPop.hidden = false;
    timeTrigger.setAttribute('aria-expanded', 'true');
    wheelHour.scrollTop = selHour * WHEEL_ITEM_H;
    wheelMin.scrollTop = selMin * WHEEL_ITEM_H;
    markWheelCol(wheelHour, selHour);
    markWheelCol(wheelMin, selMin);
    commitWheelTime();
  }

  function closeWheelPop() {
    timeWheelPop.hidden = true;
    timeTrigger.setAttribute('aria-expanded', 'false');
  }

  if (wheelHour && wheelMin) {
    buildWheelCol(wheelHour, 24, (i) => { selHour = i; markWheelCol(wheelHour, i); commitWheelTime(); });
    buildWheelCol(wheelMin, 60, (i) => { selMin = i; markWheelCol(wheelMin, i); commitWheelTime(); });

    let hRaf = 0, mRaf = 0;
    wheelHour.addEventListener('scroll', () => {
      cancelAnimationFrame(hRaf);
      hRaf = requestAnimationFrame(() => {
        const idx = Math.max(0, Math.min(23, Math.round(wheelHour.scrollTop / WHEEL_ITEM_H)));
        if (idx !== selHour) { selHour = idx; markWheelCol(wheelHour, idx); commitWheelTime(); }
      });
    }, { passive: true });
    wheelMin.addEventListener('scroll', () => {
      cancelAnimationFrame(mRaf);
      mRaf = requestAnimationFrame(() => {
        const idx = Math.max(0, Math.min(59, Math.round(wheelMin.scrollTop / WHEEL_ITEM_H)));
        if (idx !== selMin) { selMin = idx; markWheelCol(wheelMin, idx); commitWheelTime(); }
      });
    }, { passive: true });

    timeTrigger.addEventListener('click', () => {
      if (timeWheelPop.hidden) openWheelPop(); else closeWheelPop();
    });
    document.addEventListener('mousedown', (e) => {
      if (!timeWheelPop.hidden && !timeWrap.contains(e.target)) closeWheelPop();
    });
    syncWheelMode();
    if (desktopWheelMQ.addEventListener) desktopWheelMQ.addEventListener('change', syncWheelMode);
  }

  $('bookBtn').addEventListener('click', () => {
    dateEl.min = todayStr();
    closeWheelPop();
    openModal('bookModal');
  });
  $('bookForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const name = $('bName').value.trim(), date = dateEl.value, time = timeEl.value, doc = $('bDoctor').value.trim();
    const err = $('bookErr');
    ['bName', 'bDate', 'bTime'].forEach((id) => $(id).classList.remove('bad'));
    const missing = [['bName', name], ['bDate', date], ['bTime', time]].filter((x) => !x[1]);
    if (missing.length) {
      missing.forEach((x) => { const el = $(x[0]); void el.offsetWidth; el.classList.add('bad'); });
      err.textContent = 'Name, date aur time zaroori hain.'; return;
    }
    if (date < todayStr()) { dateEl.classList.add('bad'); err.textContent = 'Date guzri hui nahi ho sakti.'; return; }
    err.textContent = '';
    const msg = 'I would like to book an appointment for ' + name + ' on ' + date + ' at ' + time + (doc ? ' with ' + doc : '') + '.';
    closeWheelPop();
    closeModal($('bookModal')); e.target.reset();
    timeTriggerText.textContent = 'Select time';
    timeTriggerText.classList.add('placeholder');
    toast('Details Shifa ko bhej di gayi'); setTimeout(() => send(msg), 250);
  });

  $('newChatBtn').addEventListener('click', () => openModal('resetModal'));
  $('confirmReset').addEventListener('click', async () => {
    closeModal($('resetModal'));
    try { await fetch('/api/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session_id: sid }) }); } catch (_) {}
    sid = newSid(); try { sessionStorage.setItem('sid', sid); } catch (_) {}
    els.messages.replaceChildren(); els.chips.classList.remove('hide');
    addMsg(GREETING, 'bot'); toast('New chat shuru ho gayi');
  });

  // ---- server status ----
  function setStatus(state, text) {
    els.pill.dataset.state = state;
    els.pillText.textContent = text || (state === 'online' ? 'Online' : state === 'offline' ? 'Offline' : 'Connecting');
  }
  fetch('/api/health').then((r) => r.json()).then((h) => {
    setStatus('online', 'Online' + (h.calendar_mode ? ' · ' + h.calendar_mode : ''));
  }).catch(() => setStatus('offline'));

  // ---- mobile virtual keyboard viewport sync ----
  function syncViewport() {
    if (!window.visualViewport || !els.app) return;
    const vv = window.visualViewport;
    if (window.innerWidth <= 720 || vv.height < window.innerHeight - 50) {
      els.app.style.height = vv.height + 'px';
      els.app.style.top = vv.offsetTop + 'px';
      window.scrollTo(0, 0);
      scrollDown();
    } else {
      els.app.style.height = '';
      els.app.style.top = '';
    }
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', syncViewport);
    window.visualViewport.addEventListener('scroll', () => {
      if (window.innerWidth <= 720 || window.visualViewport.height < window.innerHeight - 50) {
        if (els.app) els.app.style.top = window.visualViewport.offsetTop + 'px';
        window.scrollTo(0, 0);
      }
    });
  }
  els.input.addEventListener('focus', () => {
    setTimeout(() => { syncViewport(); scrollDown(); }, 150);
  });

  addMsg(GREETING, 'bot');
})();
