/* Shared page behaviour: icons, phone menu, run-status details, report contents highlight. */
(function () {
  'use strict';
  if (window.lucide) lucide.createIcons({ attrs: { 'stroke-width': 1.75 } });

  const menu = document.getElementById('menubtn'), tabs = document.getElementById('tabs');
  if (menu && tabs) {
    menu.addEventListener('click', () => {
      const open = tabs.classList.toggle('open');
      menu.setAttribute('aria-expanded', String(open));
      menu.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && tabs.classList.contains('open')) { tabs.classList.remove('open'); menu.setAttribute('aria-expanded', 'false'); menu.focus(); }
    });
  }

  const nc = document.getElementById('ncbtn'), ncd = document.getElementById('ncdetail');
  if (nc && ncd) nc.addEventListener('click', () => { ncd.hidden = !ncd.hidden; nc.setAttribute('aria-expanded', String(!ncd.hidden)); });

  // report: highlight the current section in the sticky contents; close the phone contents on jump
  const links = [...document.querySelectorAll('.toc a[data-sec]')];
  if (links.length && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) links.forEach(l => {
        const on = l.dataset.sec === e.target.id;
        l.classList.toggle('on', on);
        if (on) l.setAttribute('aria-current', 'true'); else l.removeAttribute('aria-current');
      });
    }), { rootMargin: '-90px 0px -70% 0px' });
    links.forEach(l => { const s = document.getElementById(l.dataset.sec); if (s) io.observe(s); });
  }
  const tocm = document.querySelector('.tocm');
  if (tocm) tocm.querySelectorAll('a').forEach(a => a.addEventListener('click', () => { tocm.open = false; }));
})();
