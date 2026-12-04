/* SPDX-License-Identifier: GPL-3.0-or-later */
(() => {
  'use strict';
  const SOUND_KEY = 'zs-ext-sound-off';
  const MIN_KEY = 'zs-ext-bar-min';
  let _ctx: AudioContext | null = null;

  function playBarTick(kind: 'tap' | 'toggle' = 'tap', force = false) {
    try {
      if (!force && localStorage.getItem(SOUND_KEY) === '1') return;
      const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
      if (!AC) return;
      if (!_ctx) _ctx = new AC();
      if (_ctx.state === 'suspended') _ctx.resume().catch(() => {});
      const now = _ctx.currentTime;
      const osc = _ctx.createOscillator();
      const g = _ctx.createGain();
      osc.type = kind === 'toggle' ? 'triangle' : 'sine';
      osc.frequency.setValueAtTime(kind === 'toggle' ? 540 : 660, now);
      osc.frequency.exponentialRampToValueAtTime(kind === 'toggle' ? 780 : 840, now + 0.022);
      g.gain.setValueAtTime(0.0001, now);
      g.gain.exponentialRampToValueAtTime(0.014, now + 0.003);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.024);
      osc.connect(g);
      g.connect(_ctx.destination);
      osc.start(now);
      osc.stop(now + 0.028);
    } catch {}
  }

  function soundSvg(muted: boolean) {
    return muted
      ? '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/></svg>'
      : '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>';
  }

  function minSvg(minimized: boolean) {
    return minimized
      ? '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2.5"/></svg>'
      : '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"/></svg>';
  }

  const esc = (s: string) =>
    String(s || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] || c));

  (globalThis as any).ZSComposer = Object.freeze({
    mount(container: HTMLElement, options: { version?: string; provider?: string; unstableWarning?: string } = {}) {
      const bar = document.createElement('div');
      bar.id = 'zs-bar';
      bar.className = 'zs-refined';
      bar.setAttribute('role', 'region');
      bar.setAttribute('aria-label', 'ZeroScript agent controls');

      let soundOff = false;
      let minimized = false;
      try {
        soundOff = localStorage.getItem(SOUND_KEY) === '1';
        minimized = localStorage.getItem(MIN_KEY) === '1';
      } catch {}
      if (minimized) bar.classList.add('zs-minimized');

      bar.innerHTML =
        '<div class="zs-shell">' +
          '<div class="zs-atmosphere" aria-hidden="true"><span class="zs-ambient-glow"></span></div>' +
          '<div class="zs-row">' +
            '<div class="zs-identity">' +
              '<span class="zs-logo-badge"><svg class="zs-logo" viewBox="170 270 930 730" width="22" height="18" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M256 298L701 298L682 329L1065 582L946 761L709 600L663 666L746 722L783 679L932 782L798 974L586 832L217 832L474 408L199 408ZM665 358L528 577L637 649L701 556L937 717L1021 590ZM511 602L425 739L509 739L790 930L888 789L788 720L751 764Z"/></svg></span>' +
              '<span id="zs-brand">ZeroScript</span>' +
              '<span class="zs-version">v' + esc(options.version || '') + '</span>' +
            '</div>' +
            '<div class="zs-status" role="button" tabindex="0" title="Click to refresh bridge & Studio status">' +
              '<span id="zs-dot" class="off" title=""></span>' +
              '<span id="zs-state" role="status" aria-live="polite" aria-atomic="true"></span>' +
            '</div>' +
            '<div class="zs-controls">' +
              '<button id="zs-action" type="button"></button>' +
              '<button id="zs-stop" type="button" hidden>■ Stop</button>' +
              '<button id="zs-newchat" type="button" hidden aria-label="Start new agent chat" title="New agent chat"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg></button>' +
              '<button id="zs-switch" type="button" aria-label="Switch AI and options" title="Switch AI, custom prompt, MCP servers"><span id="zs-switch-name">' + esc(options.provider || '') + '</span><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>' +
              '<button id="zs-sound" type="button" class="' + (soundOff ? 'muted' : '') + '" aria-label="Toggle click sounds" title="' + (soundOff ? 'Sounds muted' : 'UI sounds on') + '">' + soundSvg(soundOff) + '</button>' +
              '<a id="zs-discord" href="https://discord.gg/D5G2HAzX8z" target="_blank" rel="noopener" aria-label="Join ZeroScript Discord" title="Community & help"><svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/></svg></a>' +
              '<button id="zs-support" type="button" aria-label="Support ZeroScript" title="Support ZeroScript"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/></svg></button>' +
              '<button id="zs-settings" type="button" aria-label="Open ZeroScript settings" title="Settings, custom prompt & MCP servers"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 3-.6 2.2-2 .9-2-.7-2 3.4 1.5 1.6v2.3L2.4 14l2 3.5 2-.6 2 1 .6 2.1h4l.6-2.2 2-.9 2 .7 2-3.5-1.5-1.5v-2.3l1.5-1.6-2-3.4-2 .6-2-1L13 3Z"/><circle cx="11" cy="12" r="3"/></svg></button>' +
              '<button id="zs-minimize" type="button" aria-expanded="' + (!minimized) + '" aria-label="' + (minimized ? 'Maximize ZeroScript bar' : 'Minimize ZeroScript bar') + '" title="' + (minimized ? 'Maximize ZeroScript bar' : 'Minimize ZeroScript bar') + '">' + minSvg(minimized) + '</button>' +
            '</div>' +
          '</div>' +
        '</div>';

      const soundBtn = bar.querySelector('#zs-sound') as HTMLButtonElement | null;
      const settingsBtn = bar.querySelector('#zs-settings') as HTMLButtonElement | null;
      const minBtn = bar.querySelector('#zs-minimize') as HTMLButtonElement | null;
      soundBtn?.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        soundOff = !soundOff;
        try { localStorage.setItem(SOUND_KEY, soundOff ? '1' : '0'); } catch {}
        soundBtn.classList.toggle('muted', soundOff);
        soundBtn.innerHTML = soundSvg(soundOff);
        soundBtn.title = soundOff ? 'Sounds muted (click to enable)' : 'UI sounds on (click to mute)';
        if (!soundOff) playBarTick('toggle', true);
      });
      settingsBtn?.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        bar.querySelector<HTMLElement>('#zs-switch')?.click();
      });
      minBtn?.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        minimized = !minimized;
        try { localStorage.setItem(MIN_KEY, minimized ? '1' : '0'); } catch {}
        bar.classList.toggle('zs-minimized', minimized);
        minBtn.innerHTML = minSvg(minimized);
        minBtn.setAttribute('aria-expanded', String(!minimized));
        const lbl = minimized ? 'Maximize ZeroScript bar' : 'Minimize ZeroScript bar';
        minBtn.setAttribute('aria-label', lbl);
        minBtn.title = lbl;
        if (minimized) {
          const m = container.querySelector('#zs-menu') as HTMLElement | null;
          if (m) m.hidden = true;
        }
        playBarTick('toggle');
      });
      bar.addEventListener('click', (e) => {
        const t = e.target as Element | null;
        if (t?.closest?.('button, a') && !t.closest('#zs-sound')) playBarTick('tap');
      });

      container.appendChild(bar);
      const menu = document.createElement('div');
      menu.id = 'zs-menu';
      menu.hidden = true;
      container.appendChild(menu);
      if (options.unstableWarning) {
        const warning = document.createElement('button');
        warning.id = 'zs-unstable';
        warning.type = 'button';
        warning.hidden = true;
        warning.setAttribute('aria-label', 'Provider may be unstable');
        warning.textContent = '⚠ unstable';
        container.appendChild(warning);
      }

      try {
        if (typeof bar.animate === 'function' && !matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
          bar.animate([{ opacity: 0.4, transform: 'translateY(4px)' }, { opacity: 1, transform: 'translateY(0)' }], {
            duration: 240,
            easing: 'cubic-bezier(0.22, 1.25, 0.36, 1)',
          });
        }
      } catch {}
    },
  });
})();
