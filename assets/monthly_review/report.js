(() => {
  'use strict';
  const tip = document.getElementById('info');
  const label = tip.querySelector('strong');
  const detail = tip.querySelector('span');
  const hits = Array.from(document.querySelectorAll('.hit'));
  const peers = new Map();
  let current = null, pinned = null, dismissed = null;
  for (const el of hits) {
    const id = el.dataset.id;
    if (!peers.has(id)) peers.set(id, []);
    peers.get(id).push(el);
  }

  function place(el) {
    const box = el.getBoundingClientRect();
    const height = tip.offsetHeight, width = tip.offsetWidth;
    const margin = 8;
    const limit = document.documentElement.clientWidth - width - margin;
    const left = Math.max(margin, Math.min(limit, box.left + (box.width - width) / 2));
    const above = box.top - height - 10;
    const top = above >= margin ? above :
        Math.max(margin, Math.min(innerHeight - height - margin, box.bottom + 10));
    tip.style.left = Math.round(left) + 'px';
    tip.style.top = Math.round(top) + 'px';
  }
  function clear() {
    if (current) {
      peers.get(current.dataset.id).forEach(node => node.classList.remove('on'));
      current = null;
    }
    if (pinned) pinned.setAttribute('aria-pressed','false');
    pinned = null;
    tip.hidden = true;
  }
  function reveal(el) {
    if (pinned || el === dismissed) return;
    if (current !== el) {
      clear();
      current = el;
      peers.get(el.dataset.id).forEach(node => node.classList.add('on'));
      label.textContent = el.dataset.label;
      detail.textContent = el.dataset.detail;
      tip.hidden = false;
    }
    place(el);
  }
  function toggle(el) {
    const close = pinned === el;
    clear();
    dismissed = close ? el : null;
    if (close) return;
    reveal(el);
    pinned = el;
    el.setAttribute('aria-pressed','true');
    place(el);
  }
  function move(el, key) {
    const items = Array.from(el.closest('.drawing').querySelectorAll('.hit'));
    const pos = items.indexOf(el);
    const isCalendar = el.classList.contains('calendar');
    const jump = isCalendar ? 7 : 1;
    const step = {ArrowLeft:-1,ArrowRight:1,ArrowUp:-jump,ArrowDown:jump};
    let next = key === 'Home' ? items[0] : key === 'End' ? items.at(-1) : items[pos+step[key]];
    if (el.classList.contains('key') && key.startsWith('Arrow')) {
      const b = el.getBoundingClientRect();
      const across = key === 'ArrowRight' || key === 'ArrowLeft';
      const forward = step[key] > 0;
      const from = across ? 'left' : 'top', to = across ? 'right' : 'bottom';
      const start = across ? 'top' : 'left', end = across ? 'bottom' : 'right';
      const middle = (b[start] + b[end])/2;
      let best = Infinity;
      next = null;
      for (const other of items) {
        const p = other.getBoundingClientRect();
        const gap = forward ? p[from]-b[to] : b[from]-p[to];
        if (gap < -0.5) continue;
        const offset = Math.max(p[start]-middle, 0, middle-p[end]);
        const score = gap + 3*offset + 0.01*Math.abs(p[start]+p[end]-2*middle);
        if (score < best) { best=score; next=other; }
      }
    }
    if (!next) return;
    clear();
    dismissed = null;
    next.focus({preventScroll:true});
    next.scrollIntoView({block:'nearest',inline:'nearest'});
    reveal(next);
  }

  for (const el of hits) {
    el.addEventListener('pointerenter', event => {
      if (event.pointerType === 'touch') return;
      dismissed = null;
      reveal(el);
    });
    el.addEventListener('pointerleave', () => {
      if (!pinned && current === el) clear();
      if (dismissed === el) dismissed = null;
    });
    el.addEventListener('focus', () => {
      el.closest('.drawing').querySelectorAll('.hit').forEach(node =>
        node.setAttribute('tabindex',node === el ? '0' : '-1'));
      dismissed = null;
      reveal(el);
    });
    el.addEventListener('blur', () => {
      if (current === el && !pinned) clear();
    });
    el.addEventListener('click', () => toggle(el));
    el.addEventListener('keydown', e => {
      if ((e.key === 'Enter' || e.key === ' ') && el.tagName !== 'BUTTON') {
        e.preventDefault();
        if (!e.repeat) toggle(el);
      } else if (['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key)) {
        e.preventDefault();
        move(el,e.key);
      }
    });
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' || e.key === 'Tab') {
      dismissed = current;
      clear();
    }
  });
  document.addEventListener('click', e => {
    if (!e.target.closest('.hit')) clear();
  });
  window.addEventListener('blur',clear);
  window.addEventListener('resize',clear);
  window.addEventListener('scroll',() => {
    if (!current) return;
    const b = current.getBoundingClientRect();
    const frame = current.closest('.drawing').getBoundingClientRect();
    if (b.bottom <= 0 || b.top >= innerHeight || b.left >= frame.right || b.right <= frame.left) clear();
    else if (pinned || document.activeElement === current) place(current);
    else clear();
  },true);
})();
