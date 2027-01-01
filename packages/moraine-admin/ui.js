// Moraine admin page: the parts every page shares. Everything also works
// without it (forms post, links link); this adds tabs, live values, copy
// buttons and the loading bar.
'use strict';
const $ = id => document.getElementById(id);
const api = async q => (await fetch('/cgi-bin/admin?api=' + q, { cache: 'no-store' })).json();

// Tabs: <div class="tabs" data-tabs> before <main>; each <section data-tab="Name">
for (const bar of document.querySelectorAll('[data-tabs]')) {
	const secs = [...document.querySelectorAll('main > [data-tab]')];
	const names = [...new Set(secs.map(s => s.dataset.tab))];
	bar.setAttribute('role', 'tablist');
	const show = n => {
		secs.forEach(s => { s.hidden = s.dataset.tab !== n; });
		[...bar.children].forEach(b => b.setAttribute('aria-selected', b.textContent === n));
	};
	for (const n of names) {
		const b = document.createElement('button');
		b.type = 'button'; b.textContent = n; b.setAttribute('role', 'tab');
		b.onclick = () => { show(n); history.replaceState(null, '', '#' + encodeURIComponent(n)); };
		bar.append(b);
	}
	const want = () => decodeURIComponent(location.hash.slice(1));
	show(names.includes(want()) ? want() : names[0]);
	addEventListener('hashchange', () => { if (names.includes(want())) { show(want()); scrollTo(0, 0); } });
}

// Copy buttons: <button data-copy="text">
document.addEventListener('click', async e => {
	const b = e.target.closest('[data-copy]');
	if (!b) return;
	const old = b.textContent;
	try {
		// the clipboard API needs https; this page is plain http
		if (navigator.clipboard) await navigator.clipboard.writeText(b.dataset.copy);
		else {
			const t = document.createElement('textarea');
			t.value = b.dataset.copy; document.body.append(t); t.select();
			document.execCommand('copy'); t.remove();
		}
		b.textContent = 'Copied';
	} catch (x) { b.textContent = 'Select it by hand'; }
	setTimeout(() => { b.textContent = old; }, 1500);
});

// Live values: elements with data-live are refreshed in place every 15 s,
// while the page is visible, so nothing you type or unfold is lost.
let busyLoading = false;
async function live() {
	if (!document.hidden && !busyLoading) {
		try {
			const u = new URL(location); u.searchParams.delete('msg'); u.hash = '';
			const d = new DOMParser().parseFromString(await (await fetch(u, { cache: 'no-store' })).text(), 'text/html');
			for (const e of document.querySelectorAll('[data-live]')) {
				const n = d.getElementById(e.id);
				if (n && n.innerHTML !== e.innerHTML && !e.contains(document.activeElement)) e.innerHTML = n.innerHTML;
			}
		} catch (x) { /* rebooting, or the network blinked */ }
	}
	setTimeout(live, 15000);
}
if (document.querySelector('[data-live]')) setTimeout(live, 15000);

// The model loading bar (same data as the bar on the console)
async function loading() {
	let p = {};
	try { p = await api('progress'); } catch (x) { /* try again */ }
	const card = $('loadcard');
	if (p.active) {
		busyLoading = true; card.hidden = false;
		$('loadbar').value = p.pct || 0;
		$('loadmodel').textContent = p.model || '';
		$('loadtxt').textContent = (p.pct || 0) + '%  ' + p.phase + ': ' + p.detail;
	} else if (busyLoading && p.active === false) {
		location.replace(location.pathname + '?msg=' + encodeURIComponent(p.rc === '0' ? 'Model loaded: ' + p.model
			: 'Loading ' + p.model + ' ended: ' + p.phase + ' ' + p.detail));
		return;
	}
	setTimeout(loading, busyLoading ? 1000 : 3000);
}
if ($('loadcard')) loading();

// The system update: progress while it installs
async function updating() {
	const box = $('updjob');
	let u;
	try { u = await api('update'); } catch (x) { setTimeout(updating, 3000); return; }
	const run = ['starting', 'downloading', 'verifying', 'writing', 'configuring'].includes(u.status);
	if (run) {
		$('updbar').value = u.progress || 0;
		$('updtxt').textContent = u.message.charAt(0).toUpperCase() + u.message.slice(1) + (u.progress ? ' (' + u.progress + '%)' : '');
		box.hidden = false; box.dataset.ran = 1;
		setTimeout(updating, 1500);
	} else if (box.dataset.ran) location.replace(location.pathname + '?page=system');
}
if ($('updjob')) updating();

// The same for a newer engine
async function engine() {
	const box = $('engjob');
	let u;
	try { u = await api('engine'); } catch (x) { setTimeout(engine, 3000); return; }
	if (['starting', 'downloading', 'checking', 'testing', 'trying'].includes(u.status)) {
		if (u.status === 'downloading') $('engbar').value = u.progress; else $('engbar').removeAttribute('value');
		$('engtxt').textContent = u.message.charAt(0).toUpperCase() + u.message.slice(1) + (u.status === 'downloading' ? ' (' + u.progress + '%)' : ' ...');
		box.hidden = false; box.dataset.ran = 1;
		setTimeout(engine, 1500);
	} else if (box.dataset.ran) location.replace(location.pathname + '?page=system#engines');
}
if ($('engjob')) engine();

// Waiting for a reboot: the boot id changes when the box is back
async function back(id) {
	try {
		const p = await Promise.race([api('ping'), new Promise((_, no) => setTimeout(no, 4000))]);
		if (p.boot !== id) {
			location.replace('/cgi-bin/admin?page=system&msg=' + encodeURIComponent('Back again: Moraine ' + p.version + (p.slot ? ', system slot ' + p.slot : '')));
			return;
		}
	} catch (x) { /* still away */ }
	setTimeout(back, 2500, id);
}
if ($('reboot')) back($('reboot').dataset.boot);

// Searching the drives for models
async function finding() {
	const f = await api('find').catch(() => ({ running: true }));
	if (f.running) setTimeout(finding, 1500); else location.reload();
}
if ($('finding')) setTimeout(finding, 1500);
