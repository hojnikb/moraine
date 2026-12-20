#!/bin/sh
# Moraine admin page. busybox httpd CGI, runs behind basic auth (user root).
# Pages: status (default), profile editor (?page=profile), model upload.
# Profile logic comes from moraine-setup itself (sourced as a library), so
# the page and the menu tool build profiles exactly the same way.

MS=/usr/sbin/moraine-setup
LOG=/var/log/llama-server.log
ACTLOG=/run/moraine/admin-action.log
MODELS=/srv/models
SELF=/cgi-bin/admin
DLD=/usr/libexec/moraine/moraine-download
THEME_FILE=/etc/moraine/admin-theme

# ---------------------------------------------------------------- lib ---
BC250_SETUP_LIB=1 . "$MS"
trap 'rm -rf "$TMP"' EXIT          # the library's trap would "clear" the terminal

esc() { sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g'; }
h() { printf %s "$1" | esc; }
urldecode() { printf '%b' "$(printf %s "$1" | sed 's/+/ /g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"; }
field() { urldecode "$(printf '%s' "$1" | tr '&' '\n' | sed -n "s/^$2=//p" | head -n1)"; }
mibs() { awk -v b="$1" 'BEGIN { printf "%d MiB", b / 1048576 }'; }
pretty_dir() { case $1 in "$MODELS") echo /models ;; "$MODELS"/*) echo "/models${1#"$MODELS"}" ;; *) echo "$1" ;; esac; }
pct() { awk -v a="$1" -v b="$2" 'BEGIN { if (b > 0) printf "%d", a * 100 / b; else print 0 }'; }
sel() { [ "$1" = "$2" ] && echo ' selected'; }
chk() { [ "$1" = "$2" ] && echo ' checked'; }
# text that ends up in shell-sourced config files: no quoting/expansion chars
safe_text() { case $1 in *[\"\$\`\\\;\|\&\<\>\']*) return 1 ;; esac; return 0; }

reply() {   # status text
	printf 'HTTP/1.1 %s\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\n\r\n%s\n' "$1" "$2"
	exit 0
}
redirect() {   # message [page]
	printf 'HTTP/1.1 303 See Other\r\nLocation: %s?%smsg=%s\r\nContent-Length: 0\r\n\r\n' \
		"$SELF" "${2:+page=$2&}" "$(printf %s "$1" | sed 's/ /+/g; s/[^A-Za-z0-9+._:,/-]//g')"
	exit 0
}

# ------------------------------------------------------- model upload ---
# The browser sends the file in 32 MiB slices (busybox httpd's
# Content-Length is 32-bit, and slices keep memory flat); each slice is
# written at its offset into NAME.part, which is renamed when complete.
upload_name() {   # sets n and d (reply exits on bad input, so no $(...) here)
	n=$(field "$QUERY_STRING" name); n=${n##*/}
	case $n in ''|.*|*[!A-Za-z0-9._+-]*) reply "400 Bad Request" "File name may only contain letters, digits, dot, dash, plus and underscore." ;; esac
	d=$(field "$QUERY_STRING" dir); : "${d:=$MODELS}"
	case $d in /models) d=$MODELS ;; /models/*) d=$MODELS/${d#/models/} ;; esac
	case $d in /*) ;; *) reply "400 Bad Request" "Give the folder as an absolute path." ;; esac
	case $d in *..*|*[!A-Za-z0-9._/+-]*) reply "400 Bad Request" "Folder names may only contain letters, digits, dot, dash, plus, underscore and /." ;; esac
	if [ ! -d "$d" ] && [ "$(field "$QUERY_STRING" mkdir)" = 1 ]; then
		case $d/ in /srv/*|/media/?*/*|/mnt/?*/*|/root/*|/home/?*/*) mkdir -p "$d" 2>/dev/null ;; esac
	fi
	d=$("$DLD" check-dir "$d" 2>&1) || reply "400 Bad Request" "$(printf %s "$d" | sed 's/^moraine-download: //')"
}
in_models() { case $1/ in "$MODELS"/*) return 0 ;; esac; return 1; }

if [ "$REQUEST_METHOD" = POST ]; then
	case $(field "$QUERY_STRING" action) in
	upload-init)
		upload_name; total=$(field "$QUERY_STRING" total)
		is_uint "$total" || reply "400 Bad Request" "bad size"
		[ -e "$d/$n" ] && reply "409 Conflict" "$n already exists in $(pretty_dir "$d")."
		free=$(df -Pk "$d" | awk 'NR==2 { print $4 }')
		[ $((total / 1024 + 1024)) -lt "${free:-0}" ] || reply "507 Insufficient Storage" "Not enough space: $((free / 1024)) MiB free, need $((total / 1048576)) MiB."
		: > "$d/$n.part"; chmod 666 "$d/$n.part"
		reply "200 OK" "ok" ;;
	upload-chunk)
		upload_name; off=$(field "$QUERY_STRING" offset)
		is_uint "$off" && [ $((off % 1048576)) -eq 0 ] || reply "400 Bad Request" "bad offset"
		[ -f "$d/$n.part" ] || reply "409 Conflict" "upload not started"
		head -c "${CONTENT_LENGTH:-0}" | dd of="$d/$n.part" bs=1M seek=$((off / 1048576)) conv=notrunc 2>/dev/null
		size=$(stat -c %s "$d/$n.part")
		[ "$size" -ge $((off + ${CONTENT_LENGTH:-0})) ] || reply "500 Internal Server Error" "short write (disk full?)"
		reply "200 OK" "$size" ;;
	upload-done)
		upload_name; total=$(field "$QUERY_STRING" total)
		size=$(stat -c %s "$d/$n.part" 2>/dev/null || echo 0)
		[ "$size" = "$total" ] || reply "409 Conflict" "size mismatch: have $size of $total bytes"
		mv -f "$d/$n.part" "$d/$n"
		if in_models "$d"; then chmod 666 "$d/$n"; else chmod 644 "$d/$n"; fi
		case $n in *.gguf|*.GGUF)
			if ! model_meta "$d/$n"; then
				in_models "$d" && { rm -f "$d/$n"; reply "422 Unprocessable Entity" "Upload finished, but the file is not a valid GGUF model; deleted."; }
				reply "200 OK" "saved to $(pretty_dir "$d")/$n (note: not a GGUF model llama.cpp can load)"
			fi ;;
		esac
		reply "200 OK" "saved to $(pretty_dir "$d")/$n" ;;
	upload-abort)
		upload_name; rm -f "$d/$n.part"; reply "200 OK" "ok" ;;
	esac
fi

# ------------------------------------------------------ JSON / text API ---
jstr() { printf %s "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr -d '\n\r\t'; }
json_head() { printf 'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n\r\n'; }
kv() { sed -n "s/^$2=//p" "$1" 2>/dev/null | head -n1; }
# Destination folder from a form: a listed folder, or a typed one
# (optionally created). Sets dest or redirects with the reason.
dest_from_form() {   # body [page]
	local pick other mk
	pick=$(field "$1" dest); other=$(field "$1" other); mk=$(field "$1" mkdir)
	if [ "$pick" = other ]; then
		case $other in /*) ;; *) redirect "Give the folder as an absolute path, e.g. /media/usb1/models" "${2:-hf}" ;; esac
		case $other in *..*|*[!A-Za-z0-9._/+-]*) redirect "Folder names may only contain letters, digits, dot, dash, plus, underscore and /" "${2:-hf}" ;; esac
		[ "$other" = /models ] && other=$MODELS
		case $other in /models/*) other=$MODELS/${other#/models/} ;; esac
		if [ ! -d "$other" ] && [ "$mk" = 1 ]; then
			case $other/ in
				/srv/*|/media/?*/*|/mnt/?*/*|/root/*|/home/?*/*) mkdir -p "$other" 2>/dev/null || redirect "Could not create $other" "${2:-hf}" ;;
				*) redirect "New folders may only be made under /models, /srv, /media/DRIVE, /mnt/DRIVE, /root or /home/USER" "${2:-hf}" ;;
			esac
		fi
		pick=$other
	fi
	: "${pick:=$MODELS}"
	dest=$("$DLD" check-dir "$pick" 2>&1) || redirect "$(printf %s "$dest" | sed 's/^moraine-download: //')" "${2:-hf}"
}

# <select> with the usual destinations plus "other folder".
dest_picker() {   # id-prefix
	local d
	printf '<div class="grid"><div><label>Save to</label><select name="dest" id="%s_dest" onchange="document.getElementById(&#39;%s_other&#39;).style.display = this.value === &#39;other&#39; ? &#39;&#39; : &#39;none&#39;">' "$1" "$1"
	"$DLD" list-dirs 2>/dev/null | while read -r d; do
		printf '<option value="%s">%s%s</option>' "$(h "$d")" "$(h "$(pretty_dir "$d")")" \
			"$( [ "$d" = "$MODELS" ] && echo ' (models)')"
	done
	printf '<option value="other">Other folder...</option></select></div>'
	printf '<div id="%s_other" style="display:none"><label>Folder (absolute path)</label><input type="text" name="other" id="%s_otherpath" placeholder="/media/usb1/stuff">' "$1" "$1"
	printf '<label style="display:inline"><input type="checkbox" name="mkdir" id="%s_mkdir" value="1" checked> create it if missing</label></div></div>\n' "$1"
}

# Is a download of this file running right now?
dl_busy() {
	local st=/run/moraine/dl/$1.state pid
	[ -f "$st" ] || return 1
	pid=$(kv "$st" pid)
	case $(kv "$st" status) in downloading|starting|checking) [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null ;; *) return 1 ;; esac
}

if [ "$REQUEST_METHOD" = GET ]; then
	case $(field "$QUERY_STRING" api) in
	progress)
		# model loading progress, written by llama-load-progress
		f=/run/moraine/load-progress
		json_head
		if [ -f "$f" ]; then
			now=$(date +%s); upd=$(kv "$f" updated); age=$((now - ${upd:-0}))
			dn=$(kv "$f" done)
			act=false; [ "$dn" != 1 ] && [ "$age" -lt 20 ] && act=true
			printf '{"active":%s,"done":%s,"rc":"%s","age":%s,"pct":%s,"phase":"%s","detail":"%s","model":"%s"}\n' \
				"$act" "$( [ "$dn" = 1 ] && echo true || echo false)" "$(jstr "$(kv "$f" rc)")" "$age" \
				"$(kv "$f" pct | tr -cd 0-9)" "$(jstr "$(kv "$f" phase)")" "$(jstr "$(kv "$f" detail)")" "$(jstr "$(kv "$f" model)")"
		else
			echo '{"active":false}'
		fi
		exit 0 ;;
	downloads)
		json_head
		printf '['
		sep=
		for st in /run/moraine/dl/*.state; do
			[ -f "$st" ] || continue
			nm=$(kv "$st" name)
			case $nm in
				*-00001-of-*.gguf) pat="${nm%-00001-of-*.gguf}-*-of-*.gguf" ;;
				*) pat=$nm ;;
			esac
			dd=$(kv "$st" dir); : "${dd:=$MODELS}"
			have=0
			for x in $dd/$pat $dd/$pat.part; do
				[ -f "$x" ] && have=$((have + $(stat -c %s "$x")))
			done
			tot=$(kv "$st" total | tr -cd 0-9); rate=$(kv "$st" rate | tr -cd 0-9); eta=$(kv "$st" eta | tr -cd 0-9)
			printf '%s{"name":"%s","dir":"%s","kind":"%s","repo":"%s","url":"%s","total":%s,"have":%s,"rate":%s,"eta":%s,"status":"%s","message":"%s","started":%s}' "$sep" \
				"$(jstr "$nm")" "$(jstr "$(pretty_dir "$dd")")" "$(jstr "$(kv "$st" kind)")" "$(jstr "$(kv "$st" repo)")" "$(jstr "$(kv "$st" url)")" \
				"${tot:-0}" "$have" "${rate:-0}" "${eta:-null}" \
				"$(jstr "$(kv "$st" status)")" "$(jstr "$(kv "$st" message)")" "$(kv "$st" started | tr -cd 0-9)"
			sep=,
		done
		echo ']'
		exit 0 ;;
	job)
		# output of a background tool run (bench / speedtest)
		j=$(field "$QUERY_STRING" name)
		case $j in bench|speedtest) ;; *) reply "400 Bad Request" "bad job" ;; esac
		printf 'HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
		if [ -f "/run/moraine/$j.pid" ] && kill -0 "$(cat "/run/moraine/$j.pid")" 2>/dev/null; then echo "[running]"; else echo "[done]"; fi
		cat "/run/moraine/$j.txt" 2>/dev/null
		exit 0 ;;
	esac
fi

# -------------------------------------------------------- system page ---
render_system() {
	local mode mask fmap total vram gtt res fixed pts i f v gmin gmax thr rec se sh w tag
	render_head "System settings"
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	mode=$(cu_mode_current); mask=",$(mask_current),"
	fmap=$(factory_map)
	cat <<EOT
<main>
<section class="card wide"><h2>GPU compute units</h2>
<form method="post" action="$SELF">
<input type="hidden" name="action" value="sys-cu">
<p><label style="display:inline"><input type="radio" name="cumode" value="0"$(chk "$mode" 0)> Stock 24 CU (safe)</label> &nbsp;
<label style="display:inline"><input type="radio" name="cumode" value="3"$(chk "$mode" 3)> 40 CU mode (all WGPs; more heat and power)</label></p>
<p class="hint">Running now: $(dmesg 2>/dev/null | grep -o 'active_cu_number [0-9]*' | tail -n1 | awk '{print $2}') CUs, loaded mode $(cat /sys/module/amdgpu/parameters/bc250_cc_write_mode 2>/dev/null). Changes apply after a reboot.</p>
$( [ -n "$fmap" ] && printf '<pre>Factory layout (this boot):\n%s</pre>' "$(printf '%s' "$fmap" | esc)")
<details$( [ "$mask" != ",," ] && echo ' open')><summary>Disable individual WGPs (boards whose unlocked units are unstable)</summary>
<p class="hint">Tick WGPs to DISABLE (1 WGP = 2 CUs). WGP 0-2 are stock, 3-4 are unlocked by 40 CU mode.</p><table><tr><th></th>
EOT
	w=0; while [ $w -lt 5 ]; do printf '<th>WGP %s</th>' "$w"; w=$((w + 1)); done; echo '</tr>'
	for se in 0 1; do for sh in 0 1; do
		printf '<tr><th>SE%s SH%s</th>' "$se" "$sh"
		w=0; while [ $w -lt 5 ]; do
			tag="$se.$sh.$w"
			case $mask in *",$tag,"*) c=' checked' ;; *) c= ;; esac
			printf '<td><input type="checkbox" name="wgp" value="%s"%s></td>' "$tag" "$c"
			w=$((w + 1))
		done
		echo '</tr>'
	done; done
	cat <<EOT
</table></details>
<div class="row"><button class="p">Save (reboot to apply)</button></div></form></section>

<section class="card wide"><h2>GPU clocks &amp; voltage (governor)</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-gov">
<p class="hint">Voltage/frequency points; the governor interpolates between them. A single point means a fixed clock, like the stock board. Voltage must not drop as frequency rises; above 1000 mV is risky.</p>
<table><tr><th>Frequency (MHz)</th><th>Voltage (mV)</th></tr>
EOT
	pts=$(gov_points)
	i=0
	for line in $(printf '%s\n' "$pts" | tr ' ' ':'); do
		f=${line%:*}; v=${line#*:}
		printf '<tr><td><input type="number" name="f%s" value="%s" min="350" max="2500"></td><td><input type="number" name="v%s" value="%s" min="650" max="1150"></td></tr>\n' "$i" "$f" "$i" "$v"
		i=$((i + 1))
	done
	n=$((i + 3)); [ $n -gt 12 ] && n=12
	while [ $i -lt $n ]; do
		printf '<tr><td><input type="number" name="f%s" min="350" max="2500" placeholder="add"></td><td><input type="number" name="v%s" min="650" max="1150"></td></tr>\n' "$i" "$i"
		i=$((i + 1))
	done
	gmin=$(gov_get frequency-range min); gmax=$(gov_get frequency-range max)
	thr=$(gov_get temperature throttling); rec=$(gov_get temperature throttling_recovery)
	cat <<EOT
</table><p class="hint">Clear both fields of a row to remove that point.</p>
<div class="grid">
<div><label>Min clock (MHz)</label><input type="number" name="gmin" value="${gmin:-1500}"></div>
<div><label>Max clock (MHz)</label><input type="number" name="gmax" value="${gmax:-1500}"></div>
<div><label>Throttle at (&deg;C)</label><input type="number" name="thr" value="${thr:-85}"></div>
<div><label>Recover at (&deg;C)</label><input type="number" name="rec" value="${rec:-75}"></div>
</div>
<div class="row"><button class="p">Save &amp; apply</button></div></form></section>
EOT
	total=$(awk '/^MemTotal:/ { print int($2/1024) }' /proc/meminfo)
	res=$(conf_get "$GTT_CONF" GTT_RESERVE_MB); fixed=$(conf_get "$GTT_CONF" GTT_MB)
	dev=$(gpu_dev)
	vram=$(( $(cat "$dev/mem_info_vram_total" 2>/dev/null || echo 0) / 1048576 ))
	gtt=$(( $(cat "$dev/mem_info_gtt_total" 2>/dev/null || echo 0) / 1048576 ))
	cat <<EOT
<section class="card"><h2>GPU memory pool (GTT)</h2>
<p class="hint">System RAM: $total MiB &middot; VRAM carve-out: $vram MiB &middot; GTT pool now: $gtt MiB. The pool is system RAM the GPU may use; the rest stays for Linux and the LLM server's CPU-side buffers.</p>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-gtt">
<label><input type="radio" name="gttmode" value="reserve"$( [ -z "$fixed" ] && echo ' checked')> RAM minus a reserve</label>
<label><input type="radio" name="gttmode" value="fixed"$( [ -n "$fixed" ] && echo ' checked')> Fixed GTT size</label>
<label>MiB (reserve 256-8192, or fixed size)</label><input type="number" name="gttval" value="${fixed:-${res:-1024}}">
<div class="row"><button class="p">Save (reboot to apply)</button></div></form></section>

<section class="card"><h2>Password</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-passwd">
<p class="hint">Root password for SSH, the console and this page.</p>
<label>New password</label><input type="password" name="pw1" autocomplete="new-password">
<label>Repeat</label><input type="password" name="pw2" autocomplete="new-password">
<div class="row"><button class="p">Change password</button></div></form></section>

<section class="card wide" id="appearance"><h2>Appearance</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-theme">
<p class="hint">How this page looks, for everyone who opens it. Changes preview live; Save keeps them.</p>
<div class="grid">
<div><label>Theme</label><select name="theme" id="th_theme">$(theme_options)</select></div>
<div><label>Font</label><select name="font" id="th_font">$(for f in "|theme default" "system|System sans-serif" "mono|Monospace" "serif|Serif" "rounded|Rounded"; do printf '<option value="%s"%s>%s</option>' "${f%%|*}" "$(sel "$(theme_get font)" "${f%%|*}")" "${f#*|}"; done)</select></div>
<div><label>Text size (px)</label><input type="number" name="size" id="th_size" min="12" max="20" value="$(theme_get size | grep -E '^[0-9]+$' || echo 15)"></div>
<div><label>Corner radius (px)</label><input type="number" name="radius" id="th_radius" min="0" max="20" value="$(theme_get radius)" placeholder="theme default"></div>
<div><label>Page width</label><select name="width" id="th_width">$(for f in "normal|Normal (1000 px)" "wide|Wide (1400 px)" "full|Full window"; do printf '<option value="%s"%s>%s</option>' "${f%%|*}" "$(sel "$(theme_get width)" "${f%%|*}")" "${f#*|}"; done)</select></div>
</div>
<details$(grep -qE '^(bg|fg|card|mut|line|acc|accfg|ok|warn|off|bad)=#' "$THEME_FILE" 2>/dev/null && echo ' open')><summary>Customize colours</summary>
<p class="hint">Tick a colour to override the theme's own. Unticked colours follow the theme.</p>
<div class="grid">$(theme_color_inputs)</div></details>
<div class="row"><button class="p">Save appearance</button>
<button type="submit" name="reset" value="1" onclick="return confirm('Back to the automatic theme with no customization?')">Reset to defaults</button></div>
</form></section>

<section class="card wide"><h2>Tools</h2>
<div class="row">
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="bench"><button>Benchmark active profile</button></form>
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="speedtest"><button>Drive read-speed test</button></form>

</div>
<p class="hint">Benchmark with the active profile's settings: llama-bench (prompt 512 + generate 128 tokens) for llama.cpp profiles, q36-bench / p36-bench (2K and 4K context) for QuarkStar / PreonStar profiles. The LLM server is stopped while it runs.</p>
<h2 style="margin-top:12px">Benchmark output</h2><pre id="job_bench">$(cat /run/moraine/bench.txt 2>/dev/null | esc)</pre>
<h2 style="margin-top:12px">Drive speed output</h2><pre id="job_speedtest">$(cat /run/moraine/speedtest.txt 2>/dev/null | esc)</pre>
</section>
</main>
<script>
async function poll(j) {
	try {
		const t = await (await fetch('?api=job&name=' + j)).text();
		const run = t.startsWith('[running]');
		document.getElementById('job_' + j).textContent = t.replace(/^\[(running|done)\]\n?/, '') + (run ? '\n... running' : '');
		if (run) setTimeout(() => poll(j), 2000);
	} catch (e) {}
}
poll('bench'); poll('speedtest');
// Appearance: live preview of the theme form (saved only with "Save").
const THEMES = $(themes_json);
const FONTS = { system: '$(font_stack system)', mono: '$(font_stack mono)', serif: '$(font_stack serif)', rounded: '$(font_stack rounded)' };
function themePreview() {
	const r = document.documentElement.style, g = id => document.getElementById(id);
	let t = g('th_theme').value;
	if (t === 'auto') t = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
	const p = THEMES[t] || {};
	for (const k of ['bg','fg','card','mut','line','acc','accfg','ok','warn','off','bad']) {
		const c = g('thc_' + k), v = g('thv_' + k);
		if (!c.checked) v.value = p[k] || v.value;
		r.setProperty('--' + k, c.checked ? v.value : (p[k] || ''));
	}
	r.setProperty('color-scheme', p.scheme || '');
	const f = g('th_font').value || (t === 'terminal' ? 'mono' : 'system');
	r.setProperty('--font', FONTS[f]);
	r.setProperty('--size', (g('th_size').value || 15) + 'px');
	const rd = g('th_radius').value;
	r.setProperty('--radius', (rd === '' ? (t === 'terminal' ? 0 : t === 'contrast' ? 4 : 10) : rd) + 'px');
	r.setProperty('--width', { normal: '1000px', wide: '1400px', full: 'none' }[g('th_width').value]);
}
document.getElementById('appearance').addEventListener('input', themePreview);
document.getElementById('appearance').addEventListener('change', themePreview);
document.querySelectorAll('#appearance input[type=color]').forEach(e => e.addEventListener('input', () => { document.getElementById('thc_' + e.id.slice(4)).checked = true; }, true));
themePreview();
</script></body></html>
EOT
	exit 0
}

# ------------------------------------------------- Hugging Face page ---
# The model files QuarkStar / PreonStar are made for (lists from moraine-setup).
engine_models_card() {   # q36|p36|llama
	local usb= list title
	[ "$1" = llama ] || engine_installed "$1" || return 0
	on_usb "$MODELS" && usb=1
	if [ "$1" = llama ]; then
		list=$LLAMA_MODELS
		echo '<section class="card wide"><h2>llama.cpp-bc250 models</h2><p class="hint">Files for the special paths of the built-in llama.cpp (<a href="https://github.com/hojnikb/llama.cpp-bc250" target="_blank">llama.cpp-bc250</a>). <b>NemoChonk-Nano-95B-A7B</b> (Mistral 5 Nano, ~50 GB) runs in NVMe mode: its experts stay on the drive and stream into a GPU expert cache (the project measured 11.3 tokens/s balanced, 6.8 quality on one board). Put it on the M.2 NVMe drive. <b>Muse Glimmer 1.5 30B</b> fits in memory; its projector adds images and video. Any other GGUF from the Hugging Face search works too. Saved to /models.</p>'
		[ -n "$usb" ] && echo '<div class="msg err">/models is on a USB drive: NVMe-mode models (NemoChonk) read experts for every token and would be very slow from here.</div>'
	elif [ "$1" = p36 ]; then
		list=$P36_MODELS
		echo '<section class="card wide"><h2>PreonStar models</h2><p class="hint">The files PreonStar is tuned for: Qwen4-35B-A3B in its own BCQ format (a folder, made with <a href="https://github.com/Trecto34/bcq-quant" target="_blank">bcq-quant</a>; the project measured ~1,200 tokens/s prefill and ~95 tokens/s generation, ~140 with MTP, on one BC-250), also as the ThinkingCap, abliterated and Unbound finetunes, or as APEX GGUFs (add the mtp-*.gguf for speculative decoding), Inkling 2 Mini as IsValorum APEX-I quants (~84 tokens/s), plus the Qwen3.6 / Qwen3.8 files it shares with QuarkStar. Other quants may not load in PreonStar (the GGUFs still work with llama.cpp). Qwen4 reads its 11 GB n-gram table from disk for every token: keep it on an NVMe/SATA SSD. Saved to /models.</p>'
	else
		list=$Q36_MODELS
		echo '<section class="card wide"><h2>QuarkStar models</h2><p class="hint">The files the QuarkStar engine is built for, now with Muse Glimmer 1.5 (with its DFlash2 draft head for speculative decoding, ~1.3x faster, and a disk-streamed vision projector). Other quants of these models may not load in QuarkStar (they still work with llama.cpp). Saved to /models. The Q4 and Flash Next files are bigger than memory and are <b>read from disk while generating</b> (SSD streaming): they need a fast NVMe/SATA SSD.</p>'
		[ -n "$usb" ] && echo '<div class="msg err">/models is on a USB drive: the SSD-streaming models (Q4, Flash Next) and Qwen4 (n-gram table read per token) would be very slow from here.</div>'
	fi
	echo '<table>'
	printf '%s\n' "$list" | while IFS='|' read -r id url name size label; do
		printf '<tr><td><b>%s</b><br><span class="hint">%s</span></td><td>%s MiB</td><td>' "$(h "$label")" "$(h "$name")" "$size"
		if [ -e "$MODELS/$name" ]; then echo '<span class="ok">in /models</span>'
		else
			q="Download $(h "$name") ($size MiB) to /models?"
			case $id in q4|flash|qw4|bcq*|q4nano|q4micro|nc|ncud) [ -n "$usb" ] && q="$q /models is on a USB drive: this model is read from disk while it generates and will be very slow." ;; esac
			printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="url-download"><input type="hidden" name="url" value="%s"><input type="hidden" name="name" value="%s"><input type="hidden" name="total" value="%s"><input type="hidden" name="dest" value="%s"><button class="p">Download</button></form>' \
				"$SELF" "'$q'" "$(h "$url")" "$(h "$name")" "$((size * 1048576))" "$MODELS"
		fi
		echo '</td></tr>'
	done
	echo '</table></section>'
}

# Vocabulary pruning: a background job in the downloads list.
prune_card() {
	[ -x /usr/bin/moraine-prune-vocab ] || return 0
	local p size
	cat <<EOT
<section class="card wide"><h2>Shrink a model's vocabulary</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="prune">
<p class="hint">Writes a copy of a model without the tokens your texts never need (most of a multilingual vocabulary is Chinese, Japanese, Korean, Cyrillic, Arabic...). The rows of the embedding and output tables are copied unchanged, no requantization; every other tensor is identical, and the result is checked. Qwen3.x: about half the vocabulary goes, ~300-400 MiB less GPU memory on the 27B (output layer) and a few percent faster generation. <b>english</b> keeps ASCII plus math, Greek, box drawing, units and currency; <b>latin</b> adds accented Latin letters (French, German, Slovenian &#269; &#353; &#382;...). Removed characters can still be written byte by byte, but the model was never trained that way: use a pruned model only for text in the kept scripts. Runs on llama.cpp and PreonStar; <b>QuarkStar refuses pruned files</b> (it has the vocabulary size built in). The new file goes next to the original (<code>NAME-vocab-POLICY.gguf</code>); the original is kept.</p>
<div class="row"><select name="src" style="flex:1">
EOT
	list_models | while IFS="$(printf '\t')" read -r p size; do
		case $p in *-vocab-*.gguf|*-00001-of-*) continue ;; esac
		[ -d "$p" ] && continue
		printf '<option value="%s">%s (%s MiB, %s)</option>\n' "$(h "$p")" "$(h "$(model_label "$p")")" "$size" "$(h "$(place_of "$p")")"
	done
	cat <<EOT
</select><select name="policy"><option value="latin">latin</option><option value="english">english</option></select>
<button class="p" onclick="return confirm('Write a pruned copy of the selected model? It runs in the background and needs about the model size in free space.')">Shrink</button></div>
</form></section>
EOT
}

# System update card (moraine-update: A/B slots, GitHub releases)
UPD=/usr/sbin/moraine-update
upd_kv() { printf '%s\n' "$1" | sed -n "s/^$2=//p" | head -n1; }
update_card() {
	[ -x "$UPD" ] || return 0
	local st lay ver slot other latest avail err job jm jp trial checked
	st=$("$UPD" status 2>/dev/null)
	lay=$(upd_kv "$st" layout); ver=$(upd_kv "$st" version)
	echo '<section class="card wide"><h2>System update</h2>'
	if [ "$lay" != ab ]; then
		printf '<p class="hint">Moraine %s on this disk uses the single-system layout of 0.8 and older, so updates can&#39;t be installed here. Reflash once with Moraine 0.9 or newer (copy /etc/moraine and your models off first); from then on updates install from this page.</p></section>\n' "$(h "$ver")"
		return 0
	fi
	slot=$(upd_kv "$st" slot | tr a-z A-Z); other=$(upd_kv "$st" other_version)
	latest=$(upd_kv "$st" latest); avail=$(upd_kv "$st" available); err=$(upd_kv "$st" error)
	job=$(upd_kv "$st" job_status); jm=$(upd_kv "$st" job_message); jp=$(upd_kv "$st" job_progress)
	trial=$(upd_kv "$st" trial); checked=$(upd_kv "$st" checked)
	cat <<EOT
<table>
<tr><th>Running</th><td>Moraine $(h "$ver"), system slot $slot</td></tr>
<tr><th>Other slot</th><td>$( [ -n "$other" ] && echo "Moraine $(h "$other")" || echo empty)</td></tr>
<tr><th>Latest release</th><td>$( [ -n "$latest" ] && echo "Moraine $(h "$latest")$( [ "$avail" = yes ] && echo ' - <b class="ok">update available</b>' || echo ' - installed')" || echo 'not checked yet')$( [ -n "$checked" ] && printf ' <span class="hint">(checked %s)</span>' "$(date -d "@$checked" '+%Y-%m-%d %H:%M' 2>/dev/null)")$( [ -n "$err" ] && printf '<br><span class="bad">%s</span>' "$(h "$err")")</td></tr>
$( [ -n "$trial" ] && printf '<tr><th>Trial boot</th><td>%s</td></tr>' "$(h "$trial")")
$( [ -n "$job" ] && printf '<tr><th>Update</th><td id="updjob">%s%s: %s</td></tr>' "$(h "$job")" "$( [ -n "$jp" ] && echo " $jp%")" "$(h "$jm")")
</table>
<div class="row">
<form class="i" method="post"><input type="hidden" name="action" value="update-check"><button>Check for updates</button></form>
EOT
	case $job in downloading|verifying|writing|configuring|starting)
		echo '<span class="hint">An update is running; this page refreshes.</span>' ;;
	*)
		[ "$avail" = yes ] && printf '<form class="i" method="post" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="update-install"><button class="p">Install Moraine %s</button></form>\n' \
			"'Download Moraine $(h "$latest") and install it into the other system slot? The running system is not changed; a reboot starts the new one.'" "$(h "$latest")"
		[ -n "$other" ] && printf '<form class="i" method="post" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="update-rollback"><button>Boot the other slot next (Moraine %s)</button></form>\n' \
			"'Boot system slot with Moraine $(h "$other") on the next reboot?'" "$(h "$other")" ;;
	esac
	cat <<EOT
</div>
<p class="hint">Releases come from <a href="https://github.com/$(h "$(sed -n 's/^UPDATE_REPO=//p' /etc/moraine/update.conf 2>/dev/null)")/releases" target="_blank">GitHub</a>. An update goes into the second system slot, keeps your settings, profiles and models, and boots once; if it doesn't come up, power-cycle and the current system boots again.</p>
</section>
EOT
}

render_hf() {
	render_head "Downloads & Uploads"
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	cat <<EOT
<main>
<section class="card wide"><h2>Download from Hugging Face</h2>
<p class="hint">Search runs in your browser against the Hugging Face API; the download itself runs on this box, straight to /models (busybox wget, ~1-2 MB RAM, resumable). Free space: $(df -Pm "$MODELS" 2>/dev/null | awk 'NR==2 { print $4 " MiB" }'). The box needs internet access.</p>
<div class="row"><input type="text" id="q" placeholder="search, e.g. qwen3 8b, gemma 3, llama 3.2" style="flex:1" onkeydown="if(event.key==='Enter')search()">
<button class="p" onclick="search()">Search</button></div>
<div id="results"></div><div id="files"></div>
</section>
$(engine_models_card llama)
$(engine_models_card q36)
$(engine_models_card p36)
$(prune_card)
<section class="card wide"><h2>Download from a URL</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="url-download">
<p class="hint">Any direct http(s) link: a model, a vision projector, a LoRA, a dataset, an ISO you forgot to grab before leaving the house. <b>.gguf</b> files get the extra treatment: a split model fetches its other parts from the same folder (give the link to <code>...-00001-of-0000N.gguf</code>), and the file is checked when it lands. Hugging Face page links (<code>/blob/</code>) are converted to download links, and the saved token is sent only to huggingface.co.</p>
<div class="row"><input type="text" name="url" placeholder="https://example.com/files/model-Q4_K_M.gguf" style="flex:1" required></div>
<div class="row"><input type="text" name="name" placeholder="save as (optional, default: name from the URL)" style="flex:1"></div>
$(dest_picker url)
<div class="row"><button class="p">Download</button></div></form></section>
<section class="card wide"><h2>Downloads</h2><div id="dls"><p class="hint">No downloads.</p></div>
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="hf-clear"><button>Clear finished</button></form>
<p class="hint">A failed download keeps its partial file: <b>Retry</b> resumes where it stopped. Clearing the list deletes the partial files of failed and cancelled downloads.</p></section>
<section class="card wide"><h2>Upload a file</h2>
<p class="hint">From this browser to the box, straight to disk in 32 MiB pieces; keep this page open until it finishes. GGUF models uploaded to /models are checked and rejected if llama.cpp can't load them.</p>
<div class="row"><input type="file" id="upfile"></div>
$(dest_picker up)
<div class="row"><button class="p" id="upbtn" onclick="upload()">Upload</button></div>
<progress id="upbar" value="0" max="100" style="display:none"></progress><p class="hint" id="upmsg"></p>
</section>
<section class="card wide"><h2>Hugging Face access token (optional)</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="hf-token">
<p class="hint">Needed only for gated or private models. Stored root-only on the box and used only for downloads. $( [ -s /etc/moraine/hf-token ] && echo '<b>A token is saved.</b>' || echo 'No token saved.') Leave empty and save to remove.</p>
<input type="password" name="token" placeholder="hf_..." autocomplete="off"> <div class="row"><button>Save token</button></div></form></section>
</main>
EOT
	cat <<'EOT'
<form id="dlf" method="post" action="/cgi-bin/admin" style="display:none">
<input type="hidden" name="action" value="hf-download"><input name="repo"><input name="file"><input name="total"></form>
<script>
const H = 'https://huggingface.co';
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const mib = b => Math.round(b / 1048576).toLocaleString() + ' MiB';
async function search() {
	const q = document.getElementById('q').value.trim(); if (!q) return;
	const r = document.getElementById('results'); r.innerHTML = '<p class="hint">Searching...</p>';
	document.getElementById('files').innerHTML = '';
	try {
		const list = await (await fetch(H + '/api/models?filter=gguf&sort=downloads&limit=25&search=' + encodeURIComponent(q))).json();
		if (!list.length) { r.innerHTML = '<p class="hint">Nothing found.</p>'; return; }
		r.innerHTML = '<table><tr><th>Repository</th><th>Downloads</th><th></th></tr>' + list.map(m =>
			'<tr><td>' + esc(m.id) + '</td><td>' + (m.downloads || 0).toLocaleString() + '</td><td><button onclick="files(\'' +
			esc(m.id) + '\')">Files</button> <a href="' + H + '/' + esc(m.id) + '" target="_blank">page</a></td></tr>').join('') + '</table>';
	} catch (e) { r.innerHTML = '<p class="bad">Search failed: ' + esc(e.message) + ' (is your browser online?)</p>'; }
}
async function files(repo) {
	const f = document.getElementById('files'); f.innerHTML = '<p class="hint">Loading file list...</p>';
	try {
		const t = await (await fetch(H + '/api/models/' + repo + '/tree/main?recursive=true')).json();
		if (!Array.isArray(t)) throw new Error(t.error || 'no access (gated model? save a token and download anyway)');
		const g = t.filter(x => x.type === 'file' && /\.gguf$/i.test(x.path) && !/mmproj/i.test(x.path));
		const groups = {};
		for (const x of g) {
			const m = x.path.match(/^(.*)-(\d{5})-of-(\d{5})\.gguf$/i);
			const key = m ? m[1] + '-00001-of-' + m[3] + '.gguf' : x.path;
			(groups[key] = groups[key] || { size: 0, parts: 0 }).size += (x.lfs ? x.lfs.size : x.size) || 0;
			groups[key].parts++;
		}
		const mm = t.filter(x => x.type === 'file' && /mmproj.*\.gguf$/i.test(x.path));
		const rows = Object.keys(groups).sort().map(k =>
			'<tr><td>' + esc(k) + (groups[k].parts > 1 ? ' <span class="hint">(' + groups[k].parts + ' parts)</span>' : '') +
			'</td><td>' + mib(groups[k].size) + '</td><td><button class="p" onclick="dl(\'' + esc(repo) + '\',\'' + esc(k) + '\',' + groups[k].size + ')">Download</button></td></tr>');
		for (const x of mm) rows.push('<tr><td>' + esc(x.path) + ' <span class="hint">(vision projector)</span></td><td>' +
			mib((x.lfs ? x.lfs.size : x.size) || 0) + '</td><td><button onclick="dl(\'' + esc(repo) + '\',\'' + esc(x.path) + '\',' + ((x.lfs ? x.lfs.size : x.size) || 0) + ')">Download</button></td></tr>');
		f.innerHTML = '<h2 style="margin-top:14px">' + esc(repo) + '</h2>' + (rows.length ? '<table><tr><th>File</th><th>Size</th><th></th></tr>' + rows.join('') + '</table>' : '<p class="hint">No GGUF files in this repository.</p>') +
			'<p class="hint">Pick a quant that fits: the file size is roughly the GPU memory the weights need, plus KV cache and compute buffers.</p>';
	} catch (e) { f.innerHTML = '<p class="bad">' + esc(e.message) + '</p>'; }
}
function dl(repo, file, size) {
	if (!confirm('Download ' + file + ' (' + mib(size) + ') to /models?')) return;
	const f = document.getElementById('dlf');
	f.repo.value = repo; f.file.value = file; f.total.value = size; f.submit();
}
const dur = s => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
	return h ? h + ' h ' + m + ' min' : m ? m + ' min ' + (s % 60) + ' s' : s + ' s'; };
const post = (action, name) => '<form class="i" method="post" action="/cgi-bin/admin"><input type="hidden" name="action" value="' + action +
	'"><input type="hidden" name="name" value="' + esc(name) + '"><button>' + (action === 'dl-cancel' ? 'Cancel' : 'Retry') + '</button></form>';
async function dls() {
	try {
		const a = await (await fetch('?api=downloads')).json();
		const d = document.getElementById('dls');
		if (!a.length) { d.innerHTML = '<p class="hint">No downloads.</p>'; }
		else d.innerHTML = '<table>' + a.map(x => {
			const run = x.status === 'downloading' || x.status === 'starting' || x.status === 'pruning';
			const pct = x.total ? Math.min(100, x.have * 100 / x.total) : 0;
			let info = mib(x.have) + (x.total ? ' / ' + mib(x.total) + ' (' + pct.toFixed(1) + ' %)' : ' (size not known yet)');
			if (run && x.rate > 0) info += '<br>' + (x.rate / 1048576).toFixed(1) + ' MiB/s' + (x.eta !== null ? ', about ' + dur(x.eta) + ' left' : '');
			else if (x.status === 'done' && x.started) info += '<br>finished';
			const bar = run && !x.total ? '<progress></progress>' : '<progress value="' + (x.status === 'done' ? 100 : pct) + '" max="100"></progress>';
			const cls = x.status === 'done' ? 'ok' : run || x.status === 'checking' ? 'warn' : 'bad';
			return '<tr><td><b>' + esc(x.name) + '</b><br><span class="hint">' + esc(x.kind === 'url' ? x.url : x.kind === 'prune' ? x.repo + ' from ' + x.url : x.repo) + '<br>&rarr; ' + esc(x.dir || '/models') + '</span></td><td style="width:45%">' + bar +
				'<br><span class="hint">' + info + '</span></td><td class="' + cls + '">' + esc(x.status) + '<br><span class="hint">' + esc(x.message) + '</span></td><td>' +
				(run ? post('dl-cancel', x.name) : (x.status === 'failed' || x.status === 'cancelled') ? post('dl-retry', x.name) : '') + '</td></tr>';
		}).join('') + '</table>';
	} catch (e) {}
	setTimeout(dls, 2000);
}
dls();
let busy = false;
async function upload() {
	const f = document.getElementById('upfile').files[0];
	const bar = document.getElementById('upbar'), msg = document.getElementById('upmsg');
	if (!f) { alert('Choose a file first.'); return; }
	if (!/^[A-Za-z0-9_+-][A-Za-z0-9._+-]*$/.test(f.name)) { alert('File name may only contain letters, digits, dot, dash, plus and underscore (rename it first).'); return; }
	const sel = document.getElementById('up_dest').value;
	const dir = sel === 'other' ? document.getElementById('up_otherpath').value.trim() : sel;
	if (!dir) { alert('Give the folder to upload into.'); return; }
	const mk = sel === 'other' && document.getElementById('up_mkdir').checked ? '&mkdir=1' : '';
	const q = 'name=' + encodeURIComponent(f.name) + '&total=' + f.size + '&dir=' + encodeURIComponent(dir);
	busy = true; document.getElementById('upbtn').disabled = true;
	bar.style.display = ''; bar.value = 0;
	const CH = 32 * 1024 * 1024, t0 = Date.now();
	try {
		let r = await fetch('?action=upload-init&' + q + mk, { method: 'POST' });
		if (!r.ok) throw new Error(await r.text());
		for (let off = 0; off < f.size; off += CH) {
			const end = Math.min(off + CH, f.size);
			r = await fetch('?action=upload-chunk&' + q + '&offset=' + off,
				{ method: 'POST', body: f.slice(off, end), headers: { 'Content-Type': 'application/octet-stream' } });
			if (!r.ok) throw new Error(await r.text());
			bar.value = end * 100 / f.size;
			const s = (Date.now() - t0) / 1000, rate = end / s;
			msg.textContent = mib(end) + ' / ' + mib(f.size) + ', ' + (rate / 1048576).toFixed(1) + ' MiB/s, about ' + dur((f.size - end) / rate) + ' left';
		}
		r = await fetch('?action=upload-done&' + q, { method: 'POST' });
		if (!r.ok) throw new Error(await r.text());
		location.href = location.pathname + '?page=hf&msg=' + encodeURIComponent('Uploaded ' + f.name + ': ' + (await r.text()).trim());
	} catch (e) {
		fetch('?action=upload-abort&' + q, { method: 'POST' });
		msg.textContent = 'Upload failed: ' + e.message;
		busy = false; document.getElementById('upbtn').disabled = false;
	}
}
window.addEventListener('beforeunload', e => { if (busy) { e.preventDefault(); e.returnValue = ''; } });
</script></body></html>
EOT
	exit 0
}

# ----------------------------------------------------- profile editor ---
# Fill M_* / A_* from a posted form.
form_to_state() {   # body
	local b=$1 i v t
	P_NAME=$(field "$b" name)
	M_PATH=$(field "$b" model)
	M_KV=$(field "$b" kv); M_CTX=$(field "$b" ctx)
	[ "$M_CTX" = custom ] && M_CTX=$(field "$b" ctx_custom)
	M_UB=$(field "$b" ub); M_NP=$(field "$b" np); M_LM=$(field "$b" lm); M_FA=$(field "$b" fa)
	M_REASON=$(field "$b" reason); M_CTXCP=$(field "$b" ctxcp)
	M_PORT=$(field "$b" port); M_ALIAS=$(field "$b" alias); M_APIKEY=$(field "$b" apikey)
	M_TEMP=$(field "$b" temp); M_EXTRA=$(field "$b" extra); M_WEBUI=$(field "$b" webui)
	M_MMPROJ=; [ "$(field "$b" vision)" = on ] && M_MMPROJ=$(field "$b" mmproj)
	for i in $(adv_ids); do adv_set "$i" "$(field "$b" "adv_$i")"; done
	M_ENGINE=$(field "$b" engine); : "${M_ENGINE:=llama}"
	Q_MTP=$(field "$b" q_mtp); Q_SSD=$(field "$b" q_ssd); Q_WARM=$(field "$b" q_warm)
	Q_SSDCACHE=$(field "$b" q_ssdcache); Q_PREFILL=$(field "$b" q_prefill)
	Q_SESS=$(field "$b" q_sess); Q_KVDISK=$(field "$b" q_kvdisk)
	M_PRESET=$(field "$b" preset); M_MOEWARM=$(field "$b" moewarm)
	: "${M_PRESET:=balanced}" "${M_MOEWARM:=on}"
}

# Values of the engine that is not shown, kept as hidden fields so switching
# engines back and forth in the editor doesn't lose them.
hidden_llama() {
	local i
	for i in ub:M_UB np:M_NP lm:M_LM fa:M_FA reason:M_REASON ctxcp:M_CTXCP alias:M_ALIAS apikey:M_APIKEY temp:M_TEMP webui:M_WEBUI preset:M_PRESET moewarm:M_MOEWARM; do
		printf '<input type="hidden" name="%s" value="%s">' "${i%%:*}" "$(h "$(eval "printf %s \"\$${i#*:}\"")")"
	done
	for i in $(adv_ids); do printf '<input type="hidden" name="adv_%s" value="%s">' "$i" "$(h "$(adv_get "$i")")"; done
	echo
}
hidden_q36() {
	local i
	for i in q_mtp:Q_MTP q_ssd:Q_SSD q_warm:Q_WARM q_ssdcache:Q_SSDCACHE q_prefill:Q_PREFILL q_sess:Q_SESS q_kvdisk:Q_KVDISK; do
		printf '<input type="hidden" name="%s" value="%s">' "${i%%:*}" "$(h "$(eval "printf %s \"\$${i#*:}\"")")"
	done
	echo
}

# Same rules as the moraine-setup wizard. Prints the first problem.
validate_state() {
	VERR=
	profile_valid_name "$P_NAME" || { VERR="Profile name: letters, digits, dot, dash, underscore (max 40)."; return; }
	case $M_PATH in "$MODELS"/*.gguf|"$MODELS"/*.GGUF|/models/*.gguf|/media/*.gguf|/mnt/*.gguf) ;;
		"$MODELS"/?*|/models/?*|/media/?*|/mnt/?*) is_bcq "$M_PATH" || { VERR="Choose a model."; return; } ;;
		*) VERR="Choose a model."; return ;; esac
	case $M_PATH in *..*) VERR="Choose a model."; return ;; esac
	model_exists "$M_PATH" || { VERR="Model file not found: $M_PATH"; return; }
	if is_bcq "$M_PATH" && [ "$M_ENGINE" != p36 ]; then VERR="A BCQ model folder runs only on PreonStar."; return; fi
	if star; then
		model_meta "$M_PATH"
		if ! star_ok; then
			if [ "$M_ENGINE" = p36 ]; then VERR="PreonStar can't run this model (Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen4-35B-A3B and Inkling 2 Mini only)."
			elif [ "$(q36_model_kind)" = nemochonk ]; then VERR="NemoChonk-Nano runs on llama.cpp (NVMe mode) only."
			elif model_pruned; then VERR="QuarkStar can't run a pruned vocabulary: use llama.cpp or PreonStar."
			else VERR="QuarkStar can't run this model (Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen3.8 Flash Next, Qwen4-35B-A3B, Muse Glimmer 1.5 and Inkling 2 Mini only)."; fi
			return
		fi
		q36_kv_valid "$M_KV" || { VERR="Invalid KV cache type for $(engine_label)."; return; }
		is_uint "$M_CTX" && [ "$M_CTX" -ge 512 ] || { VERR="Context: a number of at least 512 ($(engine_label) has no Auto)."; return; }
		case $Q_MTP in on) ;; *) Q_MTP=off ;; esac
		case $Q_SSD in on) case $(q36_model_kind):$M_ENGINE in moe:*|flash:*|qwen4:q36) ;; *) Q_SSD=off ;; esac ;; *) Q_SSD=off ;; esac
		[ "$(q36_model_kind)" = inkling ] && Q_MTP=off
		[ "$(q36_model_kind)" = qwen4 ] && ! qwen4_mtp_ok && Q_MTP=off
		[ "$(q36_model_kind)" = muse ] && [ -z "$(muse_draft_for "$M_PATH")" ] && Q_MTP=off
		case $Q_WARM in on) ;; *) Q_WARM=off ;; esac
		[ -z "$Q_PREFILL" ] || { is_uint "$Q_PREFILL" && [ "$Q_PREFILL" -ge 64 ]; } || { VERR="Prefill chunk: a number of at least 64, or empty."; return; }
		is_uint "${Q_SESS:-1}" && [ "${Q_SESS:-1}" -ge 1 ] && [ "${Q_SESS:-1}" -le 8 ] || { VERR="Sessions: 1-8."; return; }
		case $Q_SSDCACHE in ''|[0-9]|[0-9]*[0-9]|[0-9]*GB) ;; *) VERR="Expert cache: a count, or a size like 4GB."; return ;; esac
		case $Q_SSDCACHE in *[!0-9GB]*|*G*G*|*B*B*) VERR="Expert cache: a count, or a size like 4GB."; return ;; esac
		case $Q_KVDISK in ''|2048|4096|8192) ;; *) Q_KVDISK= ;; esac
		is_uint "$M_PORT" && [ "$M_PORT" -ge 1 ] && [ "$M_PORT" -le 65535 ] || { VERR="Invalid port."; return; }
		safe_text "$M_EXTRA" || { VERR="Extra args: no quotes, \$, backslash or ; | & < >."; return; }
		[ -z "$M_MMPROJ" ] || [ -f "$M_MMPROJ" ] || M_MMPROJ=
		M_WEBUI=off
		# API keys: PreonStar only (QuarkStar has none)
		[ "$M_ENGINE" = p36 ] || M_APIKEY=
		safe_text "$M_APIKEY" || { VERR="API key: no quotes, \$, backslash or ; | & < >."; return; }
		# fixed settings for Flash Next (SSD streaming, no MTP/vision/...)
		[ "$(q36_model_kind)" = flash ] && engine_set q36
		return
	fi
	M_ENGINE=llama
	model_meta "$M_PATH"
	if nvme_candidate; then
		# NVMe mode: the preset sets KV, batch and context cap
		# (the preset also sets the batch; the editor shows no fields for them)
		M_NVME=on M_KV=q8_0/q8_0 M_NP=1 M_FA=on
		{ is_uint "$M_UB" && [ "$M_UB" -ge 32 ]; } || M_UB=512
		case $M_LM in dio|none|mmap) ;; *) M_LM=dio ;; esac
		case $M_PRESET in fast|balanced|quality|quality-exact) ;; *) M_PRESET=balanced ;; esac
		case $M_MOEWARM in on|off) ;; *) M_MOEWARM=on ;; esac
		[ "$M_CTX" = 0 ] && M_CTX=auto
	else
		M_NVME=off
	fi
	case $M_KV in f16/f16|q8_0/q8_0|q8_0/q5_1|q8_0/q4_0|q4_0/q4_0|q5_1/q5_1) ;; *) VERR="Invalid KV cache type."; return ;; esac
	[ "$M_CTX" = auto ] || { is_uint "$M_CTX" && [ "$M_CTX" -ge 512 ]; } || { VERR="Context: a number of at least 512, or Auto."; return; }
	is_uint "$M_UB" && [ "$M_UB" -ge 32 ] || { VERR="Micro-batch must be a number of at least 32."; return; }
	is_uint "$M_NP" && [ "$M_NP" -ge 1 ] && [ "$M_NP" -le 16 ] || { VERR="Parallel slots: 1-16."; return; }
	case $M_LM in dio|none|mmap) ;; *) VERR="Invalid load mode."; return ;; esac
	case $M_FA in on|off|auto) ;; *) VERR="Invalid flash attention setting."; return ;; esac
	[ "$M_FA" != on ] && [ "${M_KV#*/}" != f16 ] && M_FA=on
	case $M_REASON in auto|on|off) ;; *) VERR="Invalid reasoning setting."; return ;; esac
	[ -z "$M_CTXCP" ] || is_uint "$M_CTXCP" || { VERR="Context checkpoints must be a number."; return; }
	is_uint "$M_PORT" && [ "$M_PORT" -ge 1 ] && [ "$M_PORT" -le 65535 ] || { VERR="Invalid port."; return; }
	case $M_ALIAS in *[!A-Za-z0-9._:-]*) VERR="Alias: letters, digits, . _ : - only."; return ;; esac
	[ -z "$M_TEMP" ] || echo "$M_TEMP" | grep -qE '^[0-9]+(\.[0-9]+)?$' || { VERR="Temperature must be a number."; return; }
	safe_text "$M_APIKEY" || { VERR="API key: no quotes, \$, backslash or ; | & < >."; return; }
	safe_text "$M_EXTRA" || { VERR="Extra args: no quotes, \$, backslash or ; | & < >."; return; }
	case $M_WEBUI in on|off) ;; *) M_WEBUI=off ;; esac
	[ -z "$M_MMPROJ" ] || [ -f "$M_MMPROJ" ] || M_MMPROJ=
	local i v t
	for i in $(adv_ids); do
		v=$(adv_get "$i"); [ -n "$v" ] || continue
		t=$(adv_field "$i" 2)
		case $t in
			bool) [ "$v" = on ] || adv_set "$i" "" ;;
			tri)  case $v in on|off) ;; *) adv_set "$i" "" ;; esac ;;
			int)  echo "$v" | grep -qE '^-?[0-9]+$' || { VERR="$(adv_field "$i" 5): whole number."; return; } ;;
			num)  echo "$v" | grep -qE '^-?[0-9]+(\.[0-9]+)?$' || { VERR="$(adv_field "$i" 5): number."; return; } ;;
			choice) adv_field "$i" 4 | tr ' ' '\n' | cut -d= -f1 | grep -qxF -- "$v" || adv_set "$i" "" ;;
		esac
	done
}

save_profile() {   # activate(yes/no)
	mkdir -p "$PROFILE_DIR"
	state_save "$(profile_file "$P_NAME")"
	"$MS" cli swap-refresh >/dev/null 2>&1      # swap mode: llama-swap's list
	if [ "$1" = yes ]; then
		( "$MS" cli activate "$P_NAME" > "$ACTLOG" 2>&1 </dev/null & )
		redirect "Profile $P_NAME saved; loading it now - watch the status"
	fi
	if [ "$(profile_active)" = "$P_NAME" ]; then
		redirect "Profile $P_NAME saved. It is the active profile: Activate it again to apply the changes"
	fi
	redirect "Profile $P_NAME saved"
}

# ------------------------------------------------------------- themes ---
# Saved in /etc/moraine/admin-theme (shared by every browser). A preset
# gives the colours; custom values override single colours, font, size,
# corner radius and page width.
THEMES='auto|Automatic (follows your browser light/dark)|auto
light|Moraine light|light|#f6f7f9|#1d2330|#ffffff|#667085|#e3e6ea|#2f6fdf|#ffffff|#12805c|#b25e00|#9aa1ab|#c0362c
dark|Moraine dark|dark|#12151b|#e6e9ef|#1b2029|#98a1b0|#2b3240|#6ea0ff|#ffffff|#3ccf91|#f0a847|#6b7380|#ff6b5e
glacier|Glacier (icy blue, dark)|dark|#0b1a24|#dcebf2|#12283a|#8aa8ba|#1f3b50|#4fc3d9|#06222b|#4ad09a|#f2b84b|#5f7a8c|#ff6f61
till|Glacial till (warm stone, light)|light|#ece8e1|#2b2824|#f8f6f2|#756e64|#d9d2c6|#4f7a62|#ffffff|#2f7a4a|#a8641a|#9b948a|#b33b2e
nord|Nord|dark|#2e3440|#eceff4|#3b4252|#a7b1c2|#4c566a|#88c0d0|#2e3440|#a3be8c|#ebcb8b|#7b8496|#bf616a
solarized|Solarized dark|dark|#002b36|#93a1a1|#073642|#839496|#0e4552|#268bd2|#fdf6e3|#859900|#b58900|#586e75|#dc322f
paper|Paper (sepia, light)|light|#f4ecd8|#3b3125|#fbf6ea|#7a6a55|#e0d3b8|#a0522d|#ffffff|#4d7a2e|#a0661a|#a3967f|#b03a2e
terminal|Terminal (green phosphor)|dark|#000000|#33ff66|#040d06|#1fae46|#0f3a1a|#33ff66|#000000|#33ff66|#ffcc00|#1c6e33|#ff4444
contrast|High contrast|dark|#000000|#ffffff|#000000|#e6e6e6|#ffffff|#ffd400|#000000|#00ff88|#ffd400|#bbbbbb|#ff5c5c'
THEME_VARS='bg fg card mut line acc accfg ok warn off bad'

theme_get() { sed -n "s/^$1=//p" "$THEME_FILE" 2>/dev/null | head -n1; }
theme_row() { printf '%s\n' "$THEMES" | awk -F'|' -v t="$1" '$1 == t'; }
font_stack() {
	case $1 in
		mono)    echo 'ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace' ;;
		serif)   echo 'Charter,"Bitstream Charter",Georgia,Cambria,"Times New Roman",serif' ;;
		rounded) echo 'ui-rounded,"SF Pro Rounded",Nunito,"Varela Round",system-ui,sans-serif' ;;
		*)       echo 'system-ui,-apple-system,"Segoe UI",Roboto,sans-serif' ;;
	esac
}
# CSS custom properties for a preset row
theme_vars_css() {   # row
	printf '%s\n' "$1" | awk -F'|' -v names="$THEME_VARS" '{
		n = split(names, k, " ")
		printf "color-scheme:%s;", $3
		for (i = 1; i <= n; i++) printf "--%s:%s;", k[i], $(i + 3)
	}'
}
theme_css() {
	local t row v k font size rad width
	t=$(theme_get THEME); [ -n "$(theme_row "${t:-auto}")" ] || t=auto
	if [ "${t:-auto}" = auto ]; then
		printf ':root{%s}\n' "$(theme_vars_css "$(theme_row light)")"
		printf '@media (prefers-color-scheme:dark){:root{%s}}\n' "$(theme_vars_css "$(theme_row dark)")"
	else
		printf ':root{%s}\n' "$(theme_vars_css "$(theme_row "$t")")"
	fi
	# defaults that come with a preset
	font=system rad=10
	[ "$t" = terminal ] && font=mono rad=0
	[ "$t" = contrast ] && rad=4
	printf ':root{'
	for k in $THEME_VARS; do
		v=$(theme_get "$k")
		case $v in '#'[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) printf '%s' "--$k:$v;" ;; esac
	done
	v=$(theme_get font); [ -n "$v" ] && font=$v
	size=$(theme_get size); is_uint "$size" && [ "$size" -ge 12 ] && [ "$size" -le 20 ] || size=15
	v=$(theme_get radius); is_uint "$v" && [ "$v" -le 20 ] && rad=$v
	case $(theme_get width) in wide) width=1400px ;; full) width=none ;; *) width=1000px ;; esac
	printf '%s\n' "--font:$(font_stack "$font");--size:${size}px;--radius:${rad}px;--width:$width}"
}

theme_options() {
	local cur row
	cur=$(theme_get THEME); : "${cur:=auto}"
	printf '%s\n' "$THEMES" | while IFS='|' read -r n label rest; do
		printf '<option value="%s"%s>%s</option>' "$n" "$(sel "$cur" "$n")" "$(h "$label")"
	done
}
theme_color_inputs() {
	local k label v
	for k in bg card fg mut line acc accfg ok warn off bad; do
		case $k in
			bg) label=Background ;; card) label=Cards ;; fg) label=Text ;; mut) label="Muted text" ;;
			line) label="Lines &amp; borders" ;; acc) label=Accent ;; accfg) label="Text on accent" ;;
			ok) label="Good / running" ;; warn) label=Warning ;; off) label=Inactive ;; bad) label=Error ;;
		esac
		v=$(theme_get "$k")
		printf '<div><label><input type="checkbox" name="c_%s" value="1" id="thc_%s"%s> %s</label><input type="color" name="v_%s" id="thv_%s" value="%s"></div>' \
			"$k" "$k" "$( [ -n "$v" ] && echo ' checked')" "$label" "$k" "$k" "${v:-#000000}"
	done
}
# Presets as JSON for the live preview on the settings page.
themes_json() {
	printf '%s\n' "$THEMES" | awk -F'|' -v names="$THEME_VARS" 'BEGIN { n = split(names, k, " "); printf "{" }
		{ printf "%s\"%s\":{\"scheme\":\"%s\"", (NR > 1 ? "," : ""), $1, $3
		  for (i = 1; i <= n; i++) if ($(i + 3) != "") printf ",\"%s\":\"%s\"", k[i], $(i + 3)
		  printf "}" }
		END { printf "}" }'
}

navcur() {   # highlight the current tab
	local p
	p=$(field "$QUERY_STRING" page); case $p in ''|profile) p=status ;; esac
	[ "$p" = "$1" ] && echo ' cur'
}

render_head() {   # title
	printf 'Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
	cat <<EOF
<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$(h "$1") - Moraine</title>
<style>
$(theme_css)
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:var(--size)/1.45 var(--font)}
header{padding:18px 20px 6px;max-width:var(--width);margin:auto}h1{margin:0;font-size:1.45em}h1 small{color:var(--mut);font-weight:400;font-size:.93em}
h1 a{color:inherit;text-decoration:none}.quip{color:var(--mut);font-style:italic;margin:4px 0 0}
main{max-width:var(--width);margin:auto;padding:8px 20px 30px;display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(310px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:14px 16px}.wide{grid-column:1/-1}
h2{margin:0 0 10px;font-size:1em;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
table{width:100%;border-collapse:collapse}td,th{padding:5px 4px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}th{color:var(--mut);font-weight:500}
.ok{color:var(--ok)}.warn{color:var(--warn)}.off{color:var(--off)}.bad{color:var(--bad)}
.bar{height:8px;background:var(--line);border-radius:4px;overflow:hidden;margin-top:3px}.bar i{display:block;height:100%;background:var(--acc)}
button,.btn{font:inherit;padding:6px 12px;border-radius:calc(var(--radius) * .7);border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer;text-decoration:none;display:inline-block}
button.p,.btn.p{background:var(--acc);border-color:var(--acc);color:var(--accfg)}button:hover,.btn:hover{filter:brightness(1.08)}
.btn.cur{border-color:var(--acc);box-shadow:inset 0 -2px 0 var(--acc)}
form.i{display:inline}.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;align-items:center}
.msg{max-width:calc(var(--width) - 40px);margin:10px auto 0;padding:10px 14px;border-radius:calc(var(--radius) * .8);background:var(--card);border:1px solid var(--acc)}
.err{border-color:var(--bad)}
pre{margin:0;max-height:320px;overflow:auto;font:12px/1.4 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap}
a{color:var(--acc)}input,select{font:inherit;padding:5px 7px;border-radius:calc(var(--radius) * .6);border:1px solid var(--line);background:var(--bg);color:var(--fg);max-width:100%}
input[type=text],input[type=number],select{width:100%}input[type=color]{width:46px;height:30px;padding:2px;vertical-align:middle}
label{display:block;font-size:.87em;color:var(--mut);margin-top:8px}
.grid{display:grid;gap:4px 14px;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}
.hint{font-size:.83em;color:var(--mut);margin:2px 0 0}details{margin-top:6px}summary{cursor:pointer;color:var(--acc)}
.adv{border-top:1px solid var(--line);padding:8px 0}.adv b{font-weight:600}
progress{width:100%;height:14px;accent-color:var(--acc)}input[type=radio],input[type=checkbox]{accent-color:var(--acc)}
.swatch{display:inline-block;width:14px;height:14px;border-radius:3px;border:1px solid var(--line);vertical-align:middle;margin-right:2px}
</style></head><body>
<header><h1><a href="$SELF">Moraine</a> <small>$(h "$(. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME")") &middot; $(hostname | esc)</small></h1>
<p class="quip">$(h "$(cat /run/moraine/quip 2>/dev/null)")</p>
<nav class="row"><a class="btn$(navcur status)" href="$SELF">Status &amp; profiles</a><a class="btn$(navcur system)" href="$SELF?page=system">System settings</a><a class="btn$(navcur hf)" href="$SELF?page=hf">Downloads &amp; Uploads</a></nav></header>
EOF
}

# QuarkStar / PreonStar settings for the profile editor (llama.cpp's are
# kept hidden).
render_q36_fields() {
	local ctx kv fit found custom flash= ink= e
	e=$(engine_label)
	hidden_llama
	[ "$(q36_model_kind)" = flash ] && flash=1
	[ "$(q36_model_kind)" = inkling ] && ink=1
	q36_streams_from_usb && printf '<div class="msg err">%s</div>\n' "$(h "$Q36_USB_WARNING")"
	cat <<EOF
<div class="grid">
<div><label>KV cache precision</label><select name="kv">
<option value="q8_0/q4_0"$(sel "$M_KV" q8_0/q4_0)>q8_0 / q4_0 - $e default</option>
<option value="q8_0/q8_0"$(sel "$M_KV" q8_0/q8_0)>q8_0 / q8_0</option>
<option value="f16/q8_0"$(sel "$M_KV" f16/q8_0)>f16 / q8_0</option>
<option value="f16/f16"$(sel "$M_KV" f16/f16)>f16 / f16 - full</option>
<option value="q4_0/q4_0"$(sel "$M_KV" q4_0/q4_0)>q4_0 / q4_0 - smallest</option>
</select><p class="hint">$( [ -n "$ink" ] && echo "Only 8 of Inkling's 48 looped layers keep a full-length KV cache (the rest use a 1024-token window), so long contexts stay small." || echo "Only every 4th layer keeps a KV cache, so even long contexts stay small.")</p></div>
<div><label>Context length (tokens)</label><select name="ctx">
EOF
	if [ -n "$flash" ]; then
		# Flash Next: fixed settings, a short context (prefill runs one token
		# at a time, from disk)
		cat <<EOF
<option value="2048"$(sel "$M_CTX" 2048)>2048</option>
<option value="4096"$(sel "$M_CTX" 4096)>4096 - what the project uses</option>
<option value="8192"$(sel "$M_CTX" 8192)>8192</option>
<option value="16384"$(sel "$M_CTX" 16384)>16384</option>
</select><p class="hint">Prefill runs one token at a time from disk: long prompts take minutes.</p></div>
</div>
<input type="hidden" name="q_mtp" value="off"><input type="hidden" name="q_ssd" value="on"><input type="hidden" name="q_ssdcache" value="">
<input type="hidden" name="q_sess" value="1"><input type="hidden" name="q_prefill" value=""><input type="hidden" name="q_warm" value="off"><input type="hidden" name="q_kvdisk" value="">
<p class="hint"><b>Qwen3.8 Flash Next</b> runs with fixed settings on one board: SSD streaming (22 GB of transformer weights and 28.8 GB of n-gram tables are read from disk for every token), no speculative decoding, no image input, no disk KV cache. The project measured ~2.4 tokens/s on one BC-250 with a fast NVMe SSD and recommends two boards.</p>
<h2 style="margin-top:16px">Server</h2><div class="grid">
<div><label>Port</label><input type="number" name="port" min="1" max="65535" value="$(h "$M_PORT")"></div>
<div><label>Extra args ($(engine_bin), advanced)</label><input type="text" name="extra" value="$(h "$M_EXTRA")"></div>
</div>
<p class="hint">OpenAI API at /v1 and Anthropic API at /v1/messages. $e has no API keys (anyone on your network can use it) and no web chat.</p>
EOF
		return
	fi
	found=
	for ctx in 4096 8192 16384 32768 49152 65536 98304 131072 196608 262144; do
		[ "$ctx" -gt "${MI_CTX:-262144}" ] && break
		kv=$(kv_mib "$ctx" "${M_KV%/*}" "${M_KV#*/}" | cut -d' ' -f1)
		if [ "$kv" -le "$avail" ]; then fit="fits"; else fit="TOO BIG"; fi
		[ "$ctx" = "$M_CTX" ] && found=1
		printf '<option value="%s"%s>%s - KV %s MiB - %s</option>\n' "$ctx" "$(sel "$ctx" "$M_CTX")" "$ctx" "$kv" "$fit"
	done
	custom=; [ -z "$found" ] && custom=$M_CTX
	cat <<EOF
<option value="custom"$( [ -n "$custom" ] && echo ' selected')>Custom...</option>
</select><input type="number" name="ctx_custom" min="512" placeholder="custom size" value="$custom" style="margin-top:4px">$( [ -z "$ink" ] && echo '<p class="hint">"Think Max" requests need at least 98304.</p>')</div>
$( if [ -n "$ink" ]; then echo '<input type="hidden" name="q_mtp" value="off">'; else cat <<EOM
<div><label>Speculative decoding (MTP)</label><select name="q_mtp"><option value="off"$(sel "$Q_MTP" off)>off</option><option value="on"$(sel "$Q_MTP" on)>on - faster replies</option></select><p class="hint">$( if [ "$(q36_model_kind)" = qwen4 ]; then
	if [ -n "$MI_BCQ" ]; then echo "Uses the BCQ folder's mtp.safetensors (draft 5, PreonStar's setting)."
	elif [ "$M_ENGINE" = p36 ]; then m=$(mtp_for "$M_PATH"); [ -n "$m" ] && echo "Uses $(h "$(basename "$m")") from the model's folder." || echo "<b>No mtp-*.gguf next to the model</b>: download it from the PreonStar list, or this stays off."
	else echo "Uses the draft head inside unsloth's Qwen4 GGUF (draft 2)."; fi
else echo "Uses the MTP head inside the model file (the projects' release GGUFs have one)."; fi )</p></div>
EOM
fi )
<div><label>Sessions</label><input type="number" name="q_sess" min="1" max="8" value="$(h "${Q_SESS:-1}")"><p class="hint">Conversations kept resident and batched. Each needs its own KV cache.</p></div>
<div><label>Prefill chunk</label><input type="number" name="q_prefill" min="64" value="$(h "$Q_PREFILL")" placeholder="default (1024)"><p class="hint">Prompt tokens per GPU pass.</p></div>
<div><label>Warm weights at start</label><select name="q_warm"><option value="off"$(sel "$Q_WARM" off)>off</option><option value="on"$(sel "$Q_WARM" on)>on - slower start, no first-use stalls</option></select></div>
EOF
	if [ "$(q36_model_kind)" = moe ] || [ "$(q36_model_kind):$M_ENGINE" = qwen4:q36 ]; then
		cat <<EOF
<div><label>SSD streaming (MoE experts)</label><select name="q_ssd"><option value="off"$(sel "$Q_SSD" off)>off - everything resident</option><option value="on"$(sel "$Q_SSD" on)>on - experts read from disk</option></select><p class="hint">For model files bigger than memory (Qwen3.6 Q4: switched on automatically). Needs a fast SSD; very slow from USB sticks.</p></div>
<div><label>Expert cache (SSD streaming)</label><input type="text" name="q_ssdcache" value="$(h "$Q_SSDCACHE")" placeholder="auto (or e.g. 512, 4GB)"></div>
EOF
	else
		echo '<input type="hidden" name="q_ssd" value="off"><input type="hidden" name="q_ssdcache" value="">'
	fi
	cat <<EOF
<div><label>Disk KV cache</label><select name="q_kvdisk"><option value=""$(sel "$Q_KVDISK" "")>off</option><option value="2048"$(sel "$Q_KVDISK" 2048)>on, up to 2 GiB</option><option value="4096"$(sel "$Q_KVDISK" 4096)>on, up to 4 GiB</option><option value="8192"$(sel "$Q_KVDISK" 8192)>on, up to 8 GiB</option></select><p class="hint">Saves conversation state to disk so resent long prompts (coding agents) aren't processed again. Writes to the system drive.</p></div>
</div>
<h2 style="margin-top:16px">Server</h2><div class="grid">
<div><label>Port</label><input type="number" name="port" min="1" max="65535" value="$(h "$M_PORT")"></div>
<div><label>Extra args ($(engine_bin), advanced)</label><input type="text" name="extra" value="$(h "$M_EXTRA")"></div>
$( [ "$M_ENGINE" = p36 ] && echo '<div><label>API key (empty = none)</label><input type="text" name="apikey" value="'"$(h "$M_APIKEY")"'" autocomplete="off"></div>' )
</div>
<p class="hint">OpenAI API at /v1 and Anthropic API at /v1/messages. $( if [ "$M_ENGINE" = p36 ]; then echo "With an API key, clients must send it (Authorization: Bearer KEY)."; else echo "$e has no API keys (anyone on your network can use it; swap mode adds them)."; fi ) No web chat; the model name is fixed by the engine.</p>
EOF
}

render_editor() {   # orig-name error
	local orig=$1 err=$2 budget model mm cmp avail ctx kv fit max note p size i t v cand
	[ -n "$M_PATH" ] && model_exists "$M_PATH" && model_meta "$M_PATH"
	budget=$(gpu_budget_mib)
	render_head "${P_NAME:-New profile}"
	[ -n "$err" ] && printf '<div class="msg err">%s</div>\n' "$(h "$err")"
	cat <<EOF
<main><section class="card wide"><h2>$( [ -n "$orig" ] && echo "Edit profile" || echo "New profile")</h2>
<form method="post" action="$SELF?page=profile" id="pf">
<input type="hidden" name="orig" value="$(h "$orig")">
<input type="hidden" name="prev_model" value="$(h "$M_PATH")">
<div class="grid">
<div><label>Profile name</label><input type="text" name="name" value="$(h "$P_NAME")" maxlength="40" pattern="[A-Za-z0-9._-]+" required></div>
<div style="grid-column:span 2"><label>Model</label><select name="model" onchange="this.form.elements['do'][0].click()">
<option value="">- choose a model -</option>
EOF
	list_models | while IFS="$(printf '\t')" read -r p size; do
		printf '<option value="%s"%s>%s  (%s MiB, %s)</option>\n' "$(h "$p")" "$(sel "$p" "$M_PATH")" \
			"$(h "$(model_label_bcq "$p")")" "$size" "$(h "$(place_of "$p")")"
	done
	cat <<EOF
</select><p class="hint">Models in /models and on USB drives. Get new ones under Downloads &amp; Uploads.</p></div>
</div>
EOF
	if [ -n "$M_PATH" ] && model_exists "$M_PATH"; then
		model=$(model_mem_mib "$M_PATH")
		cand=$(mmproj_for "$M_PATH")
		star && [ "$(q36_model_kind)" = flash ] && cand=
		# engine: a star engine only for the models it runs
		if star && ! star_ok; then engine_set llama; fi
		engine_set "${M_ENGINE:-llama}"
		[ -n "$MI_BCQ" ] && [ "$M_ENGINE" != p36 ] && engine_set p36
		mm=0; [ -n "$M_MMPROJ" ] && [ "$A_mmcpu" != on ] && ! star && mm=$(model_size_mib "$M_MMPROJ")
		if star; then
			model=$(q36_weights_mib); cmp=$(q36_compute_mib)
		else
			cmp=$(compute_mib)
		fi
		avail=$((budget - model - mm - cmp - 384))
		max=${MI_CTX:-131072}
		note=$(kv_mib 1024 "${M_KV%/*}" "${M_KV#*/}" | cut -d' ' -f2-)
		cat <<EOF
<p class="hint"><b>$(h "${MI_NAME:-$(model_label "$M_PATH")}")</b> &middot; $(h "$MI_ARCH") &middot; $MI_LAYERS layers &middot; trained context ${MI_CTX:-?}$( [ -n "$note" ] && printf ' &middot; %s' "$(h "$note")")</p>
EOF
		if star_ok q36 || star_ok p36; then
			cat <<EOF
<div class="grid"><div><label>Inference engine</label><select name="engine" onchange="this.form.elements['do'][0].click()">
<option value="llama"$(sel "$M_ENGINE" llama)>llama.cpp - any GGUF, all options</option>
$(star_ok q36 && echo "<option value=\"q36\"$(sel "$M_ENGINE" q36)>$( [ "$(q36_model_kind)" = flash ] && echo "QuarkStar - SSD streaming, the only practical option on one board" || echo "QuarkStar - built for this model family, faster")</option>")
$(star_ok p36 && echo "<option value=\"p36\"$(sel "$M_ENGINE" p36)>PreonStar - QuarkStar fork, BC-250 tuned$( [ "$(q36_model_kind)" = inkling ] && echo ', fastest for Inkling')</option>")
</select><p class="hint">QuarkStar and PreonStar are dedicated engines for a few model families (Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen4-35B-A3B, Inkling 2 Mini; QuarkStar also Flash Next and Muse Glimmer 1.5; PreonStar also BCQ folders), tuned on the BC-250. Only the projects' release files are guaranteed to load; API keys on PreonStar (and in swap mode), no web chat. Alpha software.$( [ "$(q36_model_kind)" = qwen4 ] && echo ' Qwen4: PreonStar is the fastest (BCQ folders run only there); every engine reads the 11 GB n-gram table from disk per token, so keep the model on an SSD.')</p></div></div>
EOF
		else
			echo '<input type="hidden" name="engine" value="llama">'
		fi
		if [ -n "$cand" ]; then
			cat <<EOF
<label><input type="checkbox" name="vision" value="on"$(chk "$M_MMPROJ" "$cand")> Image input (vision projector $(h "$(basename "$cand")"), $( star && echo "streamed from disk by $(engine_label), almost no GPU memory" || echo "costs $(model_size_mib "$cand") MiB of GPU memory"))</label>
<input type="hidden" name="mmproj" value="$(h "$cand")">
EOF
		fi
		if star; then
			render_q36_fields
		else
		hidden_q36
		if nvme; then
			printf '<input type="hidden" name="kv" value="q8_0/q8_0"><input type="hidden" name="np" value="1"><input type="hidden" name="ub" value="%s"><input type="hidden" name="lm" value="%s"><input type="hidden" name="fa" value="on">\n' "$(h "$M_UB")" "$(h "$M_LM")"
			cat <<EOF
<div class="msg">NVMe mode: this mixture-of-experts model ($(model_size_mib "$M_PATH") MiB) is bigger than the board's memory. llama.cpp-bc250 runs every layer on the GPU and reads the routed experts a token needs from the drive into a GPU expert cache, sized from the free memory at start.$(on_usb "$M_PATH" && echo ' <b>The model is on a USB drive: expect it to be several times slower than from the M.2 NVMe drive.</b>')</div>
<div class="grid">
<div><label>Preset</label><select name="preset">
<option value="balanced"$(sel "$M_PRESET" balanced)>balanced - default, cached understudies for experts on disk</option>
<option value="quality"$(sel "$M_PRESET" quality)>quality - closer to the full model, ~40% slower</option>
<option value="quality-exact"$(sel "$M_PRESET" quality-exact)>quality-exact - the router's own experts, slowest</option>
<option value="fast"$(sel "$M_PRESET" fast)>fast - 3 experts per token</option>
</select><p class="hint">All keep the KV cache in q8_0. On the board: NemoChonk-Nano 11.3 / 6.8 / 3.7 tokens/s, Flash Next ~16 / 13.5 / 4.5 (balanced / quality / quality-exact).</p></div>
<div><label>Context (tokens, 0 = preset cap)</label><input type="number" name="ctx" min="0" value="$( [ "$M_CTX" = auto ] && echo 0 || h "$M_CTX")"><p class="hint">The cap is 32K (64K for quality). More is honored, at the expert cache's expense.</p></div>
<div><label>Warm start</label><select name="moewarm"><option value="on"$(sel "$M_MOEWARM" on)>on - reload last time's cached experts</option><option value="off"$(sel "$M_MOEWARM" off)>off</option></select><p class="hint">First reply ~14 instead of ~8.5 tokens/s; ~15 s longer start.</p></div>
<div><label>Reasoning (thinking models)</label><select name="reason">
<option value="auto"$(sel "$M_REASON" auto)>model default</option><option value="on"$(sel "$M_REASON" on)>always think</option><option value="off"$(sel "$M_REASON" off)>never think</option>
</select></div>
EOF
		else
		printf '<input type="hidden" name="preset" value="%s"><input type="hidden" name="moewarm" value="%s">\n' "$(h "$M_PRESET")" "$(h "$M_MOEWARM")"
		cat <<EOF
<div class="grid">
<div><label>KV cache precision</label><select name="kv">
<option value="f16/f16"$(sel "$M_KV" f16/f16)>f16 / f16 - full (100%)</option>
<option value="q8_0/q8_0"$(sel "$M_KV" q8_0/q8_0)>q8_0 / q8_0 - recommended (53%)</option>
<option value="q8_0/q5_1"$(sel "$M_KV" q8_0/q5_1)>q8_0 / q5_1 (45%)</option>
<option value="q8_0/q4_0"$(sel "$M_KV" q8_0/q4_0)>q8_0 / q4_0 (41%)</option>
<option value="q5_1/q5_1"$(sel "$M_KV" q5_1/q5_1)>q5_1 / q5_1 - rotated, close to 8-bit (38%)</option>
<option value="q4_0/q4_0"$(sel "$M_KV" q4_0/q4_0)>q4_0 / q4_0 - smallest (28%)</option>
</select><p class="hint">Biggest memory cost after the weights. Quantized V needs flash attention.</p></div>
<div><label>Context length (tokens)</label><select name="ctx">
<option value="auto"$(sel "$M_CTX" auto)>Auto - largest that fits</option>
EOF
		found=
		for ctx in 2048 4096 8192 16384 32768 49152 65536 98304 131072 196608 262144; do
			[ "$ctx" -gt "$max" ] && break
			kv=$(kv_mib "$ctx" "${M_KV%/*}" "${M_KV#*/}" | cut -d' ' -f1)
			if [ "$A_nkvo" = on ] || [ "$kv" -le "$avail" ]; then fit="fits"; else fit="TOO BIG"; fi
			[ "$ctx" = "$M_CTX" ] && found=1
			printf '<option value="%s"%s>%s - KV %s MiB - %s</option>\n' "$ctx" "$(sel "$ctx" "$M_CTX")" "$ctx" "$kv" "$fit"
		done
		custom=; [ -z "$found" ] && [ "$M_CTX" != auto ] && custom=$M_CTX
		cat <<EOF
<option value="custom"$( [ -n "$custom" ] && echo ' selected')>Custom...</option>
</select><input type="number" name="ctx_custom" min="512" placeholder="custom size" value="$custom" style="margin-top:4px"></div>
<div><label>Micro-batch (ubatch)</label><input type="number" name="ub" min="32" value="$(h "$M_UB")"><p class="hint">Compute buffer size. 256 saves memory, 1024+ speeds up long prompts.</p></div>
<div><label>Parallel slots</label><input type="number" name="np" min="1" max="16" value="$(h "$M_NP")"><p class="hint">Requests served at once; context is shared.</p></div>
<div><label>Load mode</label><select name="lm">
<option value="dio"$(sel "$M_LM" dio)>dio - O_DIRECT, best on NVMe</option>
<option value="none"$(sel "$M_LM" none)>none - plain reads, best on USB sticks</option>
<option value="mmap"$(sel "$M_LM" mmap)>mmap - memory-mapped</option>
</select>$(on_usb "$M_PATH" && echo '<p class="hint">This model is on a USB drive: "none" is recommended.</p>')</div>
<div><label>Flash attention</label><select name="fa">
<option value="on"$(sel "$M_FA" on)>on</option><option value="auto"$(sel "$M_FA" auto)>auto</option><option value="off"$(sel "$M_FA" off)>off</option>
</select></div>
<div><label>Reasoning (thinking models)</label><select name="reason">
<option value="auto"$(sel "$M_REASON" auto)>model default</option><option value="on"$(sel "$M_REASON" on)>always think</option><option value="off"$(sel "$M_REASON" off)>never think</option>
</select></div>
EOF
		if [ -n "$MI_SWA" ] || [ -n "$MI_FAI" ] || [ -n "$MI_SSM" ] || echo "$MI_KVH" | grep -q ','; then
			cat <<EOF
<div><label>Context checkpoints</label><input type="number" name="ctxcp" min="0" value="$(h "$M_CTXCP")" placeholder="32 (default)"><p class="hint">Sliding-window/hybrid model: checkpoints live in system RAM. Fewer = less RAM.</p></div>
EOF
		fi
		fi   # nvme
		cat <<EOF
</div>
<h2 style="margin-top:16px">Server</h2><div class="grid">
<div><label>Port</label><input type="number" name="port" min="1" max="65535" value="$(h "$M_PORT")"></div>
<div><label>Alias (model name for clients)</label><input type="text" name="alias" value="$(h "${M_ALIAS:-$(model_label "$M_PATH")}")"></div>
<div><label>API key (empty = none)</label><input type="text" name="apikey" value="$(h "$M_APIKEY")" autocomplete="off"></div>
<div><label>Temperature (empty = model default)</label><input type="text" name="temp" value="$(h "$M_TEMP")"></div>
<div><label>llama.cpp web chat UI</label><select name="webui"><option value="off"$(sel "$M_WEBUI" off)>off - API only</option><option value="on"$(sel "$M_WEBUI" on)>on (~3 MB RAM while used, no GPU memory)</option></select></div>
<div><label>Extra args (advanced)</label><input type="text" name="extra" value="$(h "$M_EXTRA")"></div>
</div>
<details$( [ -n "$(adv_args)" ] && echo ' open')><summary>Advanced llama.cpp options ($(for i in $(adv_ids); do [ -n "$(adv_get "$i")" ] && echo x; done | wc -l) changed)</summary>
EOF
		for i in $(adv_ids); do
			adv_relevant "$i" || continue
			t=$(adv_field "$i" 2); v=$(adv_get "$i")
			printf '<div class="adv"><b>%s</b> &middot; <span class="hint">GPU memory: %s</span><p class="hint">%s</p>' \
				"$(h "$(adv_field "$i" 5)")" "$(h "$(adv_field "$i" 6)")" "$(h "$(adv_field "$i" 7)")"
			case $t in
			bool) printf '<select name="adv_%s"><option value="">off (default)</option><option value="on"%s>on</option></select>' "$i" "$(sel "$v" on)" ;;
			tri)  printf '<select name="adv_%s"><option value="">llama.cpp default</option><option value="on"%s>on</option><option value="off"%s>off</option></select>' "$i" "$(sel "$v" on)" "$(sel "$v" off)" ;;
			choice)
				printf '<select name="adv_%s"><option value="">llama.cpp default</option>' "$i"
				for c in $(adv_field "$i" 4); do printf '<option value="%s"%s>%s</option>' "${c%%=*}" "$(sel "$v" "${c%%=*}")" "${c#*=}"; done
				printf '</select>' ;;
			*) printf '<input type="text" name="adv_%s" value="%s" placeholder="default">' "$i" "$(h "$v")" ;;
			esac
			printf '</div>\n'
		done
		echo '</details>'
		fi
		# summary estimate
		if nvme; then
			cat <<EOF
<h2 style="margin-top:16px">Memory</h2>
<p class="hint">NVMe mode sizes itself: everything except the routed experts goes on the GPU, and the free memory left at start becomes the expert cache. The server log reports the cache size and its hit rate.</p>
EOF
		else
		# summary estimate
		if [ "$M_CTX" = auto ]; then kvs="auto"; tot="?"
		else
			kv=$(kv_mib "$M_CTX" "${M_KV%/*}" "${M_KV#*/}" | cut -d' ' -f1)
			if [ "$A_nkvo" = on ]; then tot=$((model + mm + cmp)); kvs="$kv MiB (system RAM)"
			else tot=$((model + mm + kv + cmp)); kvs="$kv MiB"; fi
		fi
		cls=ok; [ "$tot" != "?" ] && [ "$tot" -gt $((budget - 384)) ] && cls=bad
		cat <<EOF
<h2 style="margin-top:16px">Memory estimate</h2>
<table><tr><th>Weights</th><td>$model MiB</td></tr>
$( [ "$mm" -gt 0 ] && printf '<tr><th>Vision projector</th><td>%s MiB</td></tr>' "$mm")
<tr><th>KV cache</th><td>$(h "$kvs")</td></tr>
<tr><th>Compute buffers</th><td>~$cmp MiB$( star && echo " ($(engine_label) graph, rough)")</td></tr>
<tr><th>Total / GPU memory</th><td class="$cls"><b>$tot MiB</b> of $budget MiB$( [ "$cls" = bad ] && echo ' - will not fit')</td></tr></table>
<p class="hint">Estimates; the server log shows the real allocations$( star && echo ' (QuarkStar/PreonStar: the "context buffers" line)')$( star && [ "$Q_SSD" = on ] && echo '. With SSD streaming only part of the weights stays in memory; the weights figure is a rough third of the file')$( star && [ "$(q36_model_kind)" = moe ] && [ "$Q_MTP" != on ] && [ "$MI_LAYERS" = 41 ] && echo '. The MTP head (~318 MiB) stays on disk unless speculative decoding is on'). Press "Update estimate" after changing settings.</p>
EOF
		fi
	fi
	cat <<EOF
<div class="row" style="margin-top:14px">
<button name="do" value="estimate">Update estimate</button>
<button name="do" value="save">Save</button>
<button name="do" value="activate" class="p">Save &amp; activate</button>
<a class="btn" href="$SELF">Cancel</a>
</div></form></section></main></body></html>
EOF
	exit 0
}

page=$(field "$QUERY_STRING" page)
if [ "$page" = profile ]; then
	if [ "$REQUEST_METHOD" = POST ]; then
		body=$(head -c "${CONTENT_LENGTH:-0}" 2>/dev/null)
		orig=$(field "$body" orig)
		state_load /none
		prev=$M_PATH
		form_to_state "$body"
		do=$(field "$body" do)
		# newly chosen model: sensible defaults for it
		if [ "$M_PATH" != "$(field "$body" prev_model)" ] && model_exists "$M_PATH"; then
			if on_usb "$M_PATH"; then M_LM=none; else M_LM=dio; fi
			M_ALIAS=$(model_label "$M_PATH"); M_MMPROJ=
			is_bcq "$M_PATH" && M_ENGINE=p36
		fi
		if [ "$do" = estimate ] || [ -z "$do" ]; then
			render_editor "$orig" ""
		fi
		validate_state
		[ -n "$VERR" ] && render_editor "$orig" "$VERR"
		if [ -n "$orig" ] && [ "$orig" != "$P_NAME" ] && [ -f "$(profile_file "$P_NAME")" ]; then
			render_editor "$orig" "A profile named $P_NAME already exists."
		fi
		if [ -z "$orig" ] && [ -f "$(profile_file "$P_NAME")" ]; then
			render_editor "$orig" "A profile named $P_NAME already exists. Edit it instead, or pick another name."
		fi
		if [ -n "$orig" ] && [ "$orig" != "$P_NAME" ]; then
			rm -f "$(profile_file "$orig")"
			[ "$(profile_active)" = "$orig" ] && echo "$P_NAME" > "$ACTIVE_FILE"
		fi
		[ -z "$M_ALIAS" ] && M_ALIAS=$(model_label "$M_PATH")
		save_profile "$( [ "$do" = activate ] && echo yes || echo no)"
	fi
	name=$(field "$QUERY_STRING" name)
	if [ -n "$name" ] && profile_valid_name "$name" && [ -f "$(profile_file "$name")" ]; then
		state_load "$(profile_file "$name")"
		render_editor "$name" ""
	fi
	state_load /none
	render_editor "" ""
fi

# -------------------------------------------------------- main actions ---
if [ "$REQUEST_METHOD" = POST ]; then
	body=$(head -c "${CONTENT_LENGTH:-0}" 2>/dev/null)
	action=$(field "$body" action)
	prof=$(field "$body" profile)
	mkdir -p /run/moraine
	case $action in
	activate)
		profile_valid_name "$prof" || redirect "Invalid profile name"
		( "$MS" cli activate "$prof" > "$ACTLOG" 2>&1 </dev/null & )
		redirect "Activating profile $prof - watch the status below" ;;
	delete)
		profile_valid_name "$prof" && [ -f "$(profile_file "$prof")" ] || redirect "No such profile"
		rm -f "$(profile_file "$prof")"
		[ "$(profile_active)" = "$prof" ] && rm -f "$ACTIVE_FILE"
		"$MS" cli swap-refresh >/dev/null 2>&1
		redirect "Profile $prof deleted (the model file was not touched)" ;;
	mode-swap|mode-single)
		if err=$("$MS" cli mode "${action#mode-}" 2>&1); then
			redirect "Server mode: ${action#mode-}$( [ "$action" = mode-swap ] && echo " - every profile is now served on port $(conf_get "$LLAMA_CONF" LLAMA_PORT); the request's model picks it")"
		fi
		redirect "Server mode not changed: $(printf %s "$err" | tail -n1)" ;;
	start)
		( "$MS" cli start > "$ACTLOG" 2>&1 </dev/null & )
		redirect "Starting the LLM server" ;;
	stop)
		"$MS" cli stop > "$ACTLOG" 2>&1
		redirect "LLM server stopped, model unloaded" ;;
	boot-on)  "$MS" cli boot on;  redirect "The LLM server will start at boot" ;;
	boot-off) "$MS" cli boot off; redirect "The LLM server will not start at boot" ;;
	hf-download)
		repo=$(field "$body" repo); file=$(field "$body" file); total=$(field "$body" total)
		case $repo in */*) ;; *) redirect "Invalid repository" hf ;; esac
		case "$repo$file" in *[!A-Za-z0-9._/-]*|*..*) redirect "Invalid repository or file name" hf ;; esac
		case $file in *.gguf|*.GGUF) ;; *) redirect "Only .gguf files" hf ;; esac
		is_uint "$total" || total=0
		free=$(df -Pk "$MODELS" | awk 'NR==2 { print $4 }')
		[ "$total" -gt 0 ] && [ $((total / 1024 + 1024)) -ge "${free:-0}" ] && redirect "Not enough space in /models: $((${free:-0} / 1024)) MiB free, need $((total / 1048576)) MiB" hf
		dl_busy "${file##*/}" && redirect "${file##*/} is already downloading" hf
		setsid "$DLD" hf "$repo" "$file" "$total" </dev/null >/dev/null 2>&1 &
		redirect "Downloading ${file##*/} from $repo" hf ;;
	url-download)
		u=$(field "$body" url); nm=$(field "$body" name)
		# a whole Hugging Face repository (BCQ model folders), from the lists
		case $u in hfrepo:*)
			r=${u#hfrepo:}
			case $r in */*) ;; *) redirect "Invalid repository" hf ;; esac
			case $r in *[!A-Za-z0-9._/-]*|*..*|/*|*/*/*) redirect "Invalid repository" hf ;; esac
			case $nm in ''|*[!A-Za-z0-9._+-]*|.*) nm=${r##*/} ;; esac
			dest_from_form "$body"
			[ -e "$dest/$nm" ] && redirect "$nm already exists in $(pretty_dir "$dest")" hf
			dl_busy "$nm" && redirect "$nm is already downloading" hf
			setsid "$DLD" -d "$dest" hfrepo "$r" "$nm" </dev/null >/dev/null 2>&1 &
			redirect "Downloading $r as the folder $nm in $(pretty_dir "$dest")" hf ;;
		esac
		case $u in http://?*|https://?*) ;; *) redirect "Give an http:// or https:// link" hf ;; esac
		case $u in *[!-A-Za-z0-9._~:/?#@!\&+,\;=%]*) redirect "The URL contains characters that are not allowed (spaces or quotes?)" hf ;; esac
		rn=${u%%[?#]*}; rn=${rn##*/}
		[ -n "$nm" ] || nm=$rn
		# split GGUF: the parts keep their server names
		case $rn in *-00001-of-*.gguf|*-00001-of-*.GGUF) nm=$rn ;; esac
		case $nm in ''|*[!A-Za-z0-9._+-]*|.*) redirect "Invalid file name: use letters, digits, dot, dash, plus and underscore (or give one under Save as)" hf ;; esac
		dest_from_form "$body"
		[ -e "$dest/$nm" ] && redirect "$nm already exists in $(pretty_dir "$dest")" hf
		dl_busy "$nm" && redirect "$nm is already downloading" hf
		tot=$(field "$body" total); is_uint "$tot" || tot=0
		setsid "$DLD" -d "$dest" url "$u" "$nm" "$tot" </dev/null >/dev/null 2>&1 &
		redirect "Downloading $nm to $(pretty_dir "$dest")" hf ;;
	prune)
		src=$(field "$body" src); pol=$(field "$body" policy)
		case $pol in english|latin) ;; *) redirect "Unknown vocabulary policy" hf ;; esac
		case $src in "$MODELS"/*.gguf|/models/*.gguf|/media/*.gguf|/mnt/*.gguf) ;; *) redirect "Choose a model" hf ;; esac
		case $src in *..*) redirect "Choose a model" hf ;; esac
		[ -f "$src" ] || redirect "Model file not found" hf
		nm=$(basename "$src"); nm="${nm%.*}-vocab-$pol.gguf"
		dl_busy "$nm" && redirect "$nm is already being written" hf
		setsid "$DLD" prune "$src" "$pol" </dev/null >/dev/null 2>&1 &
		redirect "Writing $nm (vocabulary: $pol); progress below" hf ;;
	dl-retry)
		nm=$(field "$body" name); nm=${nm##*/}
		st=/run/moraine/dl/$nm.state
		[ -f "$st" ] || redirect "No such download" hf
		dl_busy "$nm" && redirect "$nm is already downloading" hf
		a1=$(kv "$st" a1); a2=$(kv "$st" a2); dd=$(kv "$st" dir); : "${dd:=$MODELS}"
		case $(kv "$st" kind) in
			url)   setsid "$DLD" -d "$dd" url "$a1" "$a2" </dev/null >/dev/null 2>&1 & ;;
			hfrepo) setsid "$DLD" -d "$dd" hfrepo "$a1" "$a2" </dev/null >/dev/null 2>&1 & ;;
			prune) setsid "$DLD" prune "$a1" "$a2" </dev/null >/dev/null 2>&1 & ;;
			*)     setsid "$DLD" -d "$dd" hf "$a1" "$a2" "$(kv "$st" total | tr -cd 0-9)" </dev/null >/dev/null 2>&1 & ;;
		esac
		redirect "Resuming $nm" hf ;;
	hf-cancel|dl-cancel)
		nm=$(field "$body" name); nm=${nm##*/}
		st=/run/moraine/dl/$nm.state
		[ -f "$st" ] || redirect "No such download" hf
		pid=$(kv "$st" pid)
		[ -f "/run/moraine/dl/$nm.wget" ] && kill "$(cat "/run/moraine/dl/$nm.wget")" 2>/dev/null
		[ -n "$pid" ] && kill "$pid" 2>/dev/null
		redirect "Download of $nm cancelled" hf ;;
	hf-clear)
		for st in /run/moraine/dl/*.state; do
			[ -f "$st" ] || continue
			case $(kv "$st" status) in
			downloading|starting|checking|pruning) ;;
			*)	nm=$(kv "$st" name); dd=$(kv "$st" dir); : "${dd:=$MODELS}"
				case $nm in
					*-00001-of-*.gguf) rm -f "$dd/${nm%-00001-of-*.gguf}"-*-of-*.gguf.part ;;
					?*) rm -f "$dd/$nm.part" ;;
				esac
				rm -f "$st" ;;
			esac
		done
		redirect "Finished downloads cleared from the list" hf ;;
	hf-token)
		tok=$(field "$body" token)
		if [ -z "$tok" ]; then rm -f /etc/moraine/hf-token; redirect "Hugging Face token removed" hf; fi
		case $tok in *[!A-Za-z0-9_-]*) redirect "That does not look like a Hugging Face token" hf ;; esac
		umask 077; printf '%s\n' "$tok" > /etc/moraine/hf-token
		redirect "Hugging Face token saved (used for gated and private models)" hf ;;
	sys-cu)
		m=$(field "$body" cumode)
		case $m in 0|3) ;; *) redirect "Invalid CU mode" system ;; esac
		if grep -q '^options amdgpu .*bc250_cc_write_mode=' "$CU_CONF" 2>/dev/null; then
			sed -i "s/bc250_cc_write_mode=[0-9]*/bc250_cc_write_mode=$m/" "$CU_CONF"
		else
			echo "options amdgpu bc250_cc_write_mode=$m" >> "$CU_CONF"
		fi
		list=$(printf '%s' "$body" | tr '&' '\n' | sed -n 's/^wgp=//p' | sed 's/%2E/./g; s/%2e/./g' | grep -E '^[01]\.[01]\.[0-4]$' | tr '\n' ',' | sed 's/,$//')
		for sa in 0.0 0.1 1.0 1.1; do
			[ "$(echo "$list" | tr ',' '\n' | grep -c "^$sa\.")" -ge 5 ] && redirect "Refusing to disable all 5 WGPs of shader array $sa" system
		done
		if [ -n "$list" ]; then
			printf '# Written by the Moraine admin page. Format SE.SH.WGP (1 WGP = 2 CUs).\noptions amdgpu disable_cu=%s\n' "$list" > "$MASK_CONF"
		else
			rm -f "$MASK_CONF"
		fi
		redirect "Saved: $( [ "$m" = 3 ] && echo '40 CU mode' || echo 'stock 24 CU')$( [ -n "$list" ] && echo ", disabled WGPs $list"). Reboot to apply" system ;;
	sys-gov)
		pts=$TMP/pts; : > "$pts"
		i=0
		while [ $i -lt 12 ]; do
			f=$(field "$body" "f$i"); v=$(field "$body" "v$i")
			if [ -n "$f$v" ]; then
				is_uint "$f" && is_uint "$v" || redirect "Governor: frequency and voltage must be whole numbers" system
				echo "$f $v" >> "$pts"
			fi
			i=$((i + 1))
		done
		sort -n "$pts" -o "$pts"
		mn=$(field "$body" gmin); mx=$(field "$body" gmax); thr=$(field "$body" thr); rec=$(field "$body" rec)
		is_uint "$mn" && is_uint "$mx" && [ "$mn" -le "$mx" ] || redirect "Governor: need min <= max clock" system
		is_uint "$thr" && is_uint "$rec" && [ "$rec" -lt "$thr" ] && [ "$thr" -le 100 ] || redirect "Governor: need recover < throttle <= 100" system
		err=$(gov_validate "$pts" | head -n1)
		[ -n "$err" ] && redirect "Governor: $err" system
		top=$(tail -n1 "$pts" | cut -d' ' -f1)
		[ "$mx" -gt "$top" ] && redirect "Governor: max clock $mx MHz is above the highest point ($top MHz)" system
		gov_write "$pts" "$mn" "$mx" "$thr" "$rec"
		if gov_restart; then redirect "Governor settings saved and applied" system
		else cp -p "$GOV_CONF.bak" "$GOV_CONF"; gov_restart; redirect "The governor did not start with these settings; previous settings restored" system; fi ;;
	sys-gtt)
		gm=$(field "$body" gttmode); gv=$(field "$body" gttval)
		total=$(awk '/^MemTotal:/ { print int($2/1024) }' /proc/meminfo)
		is_uint "$gv" || redirect "GTT: enter a number of MiB" system
		if [ "$gm" = fixed ]; then
			[ "$gv" -ge 1024 ] && [ "$gv" -le $((total - 256)) ] || redirect "GTT: fixed size must be 1024-$((total - 256)) MiB" system
			printf '# Written by the Moraine admin page.\nGTT_RESERVE_MB="1024"\nGTT_MB="%s"\n' "$gv" > "$GTT_CONF"
		else
			[ "$gv" -ge 256 ] && [ "$gv" -le 8192 ] || redirect "GTT: reserve must be 256-8192 MiB" system
			printf '# Written by the Moraine admin page.\nGTT_RESERVE_MB="%s"\nGTT_MB=""\n' "$gv" > "$GTT_CONF"
		fi
		redirect "GTT pool setting saved. Reboot to apply" system ;;
	sys-theme)
		if [ "$(field "$body" reset)" = 1 ]; then rm -f "$THEME_FILE"; redirect "Appearance reset to the automatic theme" system; fi
		t=$(field "$body" theme); [ -n "$(theme_row "$t")" ] || redirect "Unknown theme" system
		f=$(field "$body" font); case $f in ''|system|mono|serif|rounded) ;; *) redirect "Unknown font" system ;; esac
		sz=$(field "$body" size); is_uint "$sz" && [ "$sz" -ge 12 ] && [ "$sz" -le 20 ] || redirect "Text size must be 12-20 px" system
		rd=$(field "$body" radius); [ -z "$rd" ] || { is_uint "$rd" && [ "$rd" -le 20 ]; } || redirect "Corner radius must be 0-20 px (or empty)" system
		w=$(field "$body" width); case $w in normal|wide|full) ;; *) w=normal ;; esac
		{
			echo "# Moraine admin page appearance (written by System settings)"
			echo "THEME=$t"; echo "font=$f"; echo "size=$sz"; echo "radius=$rd"; echo "width=$w"
			for k in $THEME_VARS; do
				[ "$(field "$body" "c_$k")" = 1 ] || continue
				v=$(field "$body" "v_$k")
				case $v in '#'[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) echo "$k=$v" ;; esac
			done
		} > "$THEME_FILE.tmp" && mv -f "$THEME_FILE.tmp" "$THEME_FILE"
		redirect "Appearance saved" system ;;
	sys-passwd)
		a=$(field "$body" pw1); b=$(field "$body" pw2)
		[ "$a" = "$b" ] || redirect "The passwords did not match" system
		[ ${#a} -ge 4 ] || redirect "Use at least 4 characters" system
		case $a in *[[:cntrl:]]*|*:*) redirect "Password may not contain colons or control characters" system ;; esac
		if printf 'root:%s\n' "$a" | chpasswd -c sha512 >/dev/null 2>&1; then
			rm -f /etc/moraine/default-password
			moraine-admin-passwd "$a"
			redirect "Password changed for SSH, console and this page. Your browser will ask for it again" system
		fi
		redirect "Changing the password failed" system ;;
	bench|speedtest)
		if [ -f "/run/moraine/$action.pid" ] && kill -0 "$(cat "/run/moraine/$action.pid")" 2>/dev/null; then
			redirect "$action is already running" system
		fi
		( "$MS" cli "$action" > "/run/moraine/$action.txt" 2>&1 </dev/null & echo $! > "/run/moraine/$action.pid" )
		redirect "$( [ "$action" = bench ] && echo 'Benchmark started (1-3 minutes; the server is stopped meanwhile)' || echo 'Drive speed test started')" system ;;
	update-check)
		"$UPD" check >/dev/null 2>&1
		redirect "Checked GitHub for a new release" ;;
	update-install)
		if err=$("$UPD" install 2>&1); then redirect "Update started: it downloads and installs in the background"
		else redirect "Update not started: $(printf %s "$err" | tail -n1)"; fi ;;
	update-rollback)
		if err=$("$UPD" rollback 2>&1); then redirect "$(printf %s "$err" | tail -n1)"
		else redirect "Not changed: $(printf %s "$err" | tail -n1)"; fi ;;
	reboot)
		( sleep 2; reboot ) >/dev/null 2>&1 </dev/null &
		redirect "Rebooting - this page comes back in about a minute" ;;
	*) redirect "Unknown action" ;;
	esac
fi

# ---------------------------------------------------------- status page --
msg=$(field "$QUERY_STRING" msg)
case $page in
	system) render_system ;;
	hf) render_hf ;;
esac
eval "$("$MS" cli state 2>/dev/null)"          # mode active running boot
port=$(conf_get "$LLAMA_CONF" LLAMA_PORT); : "${port:=8080}"
host=${HTTP_HOST%%:*}; : "${host:=$(hostname)}"
healthy=no
/usr/libexec/moraine/llm-ready 2 && healthy=yes
engine=$(conf_get "$LLAMA_CONF" LLAMA_ENGINE); : "${engine:=llama}"
swaprun=
if [ "$mode" = swap ] && [ "$running" = yes ]; then
	k=$(conf_get "$LLAMA_CONF" LLAMA_API_KEY)
	if [ -n "$k" ]; then swaprun=$(wget -q -T 2 -O - --header "Authorization: Bearer $k" "http://127.0.0.1:$port/running" 2>/dev/null)
	else swaprun=$(wget -q -T 2 -O - "http://127.0.0.1:$port/running" 2>/dev/null); fi
	swaprun=$(printf %s "$swaprun" | jq -r '[.running[] | "\(.model) (\(.state))"] | join(", ")' 2>/dev/null)
fi

dev=$(gpu_dev)
if [ -n "$dev" ]; then
	vu=$(cat "$dev/mem_info_vram_used" 2>/dev/null || echo 0); vt=$(cat "$dev/mem_info_vram_total" 2>/dev/null || echo 0)
	gu=$(cat "$dev/mem_info_gtt_used" 2>/dev/null || echo 0);  gt=$(cat "$dev/mem_info_gtt_total" 2>/dev/null || echo 0)
	temp=
	for hw in "$dev"/hwmon/hwmon*; do
		[ -r "$hw/temp1_input" ] && temp="$(($(cat "$hw/temp1_input") / 1000)) &deg;C"
	done
fi
cumode=$(cat /sys/module/amdgpu/parameters/bc250_cc_write_mode 2>/dev/null)
cus=$(dmesg 2>/dev/null | grep -o 'active_cu_number [0-9]*' | tail -n1 | awk '{print $2}')
memavail=$(awk '/^MemAvailable:/ { printf "%d MiB", $2 / 1024 }' /proc/meminfo)
memtotal=$(awk '/^MemTotal:/ { printf "%d MiB", $2 / 1024 }' /proc/meminfo)
uptime=$(awk '{ d = int($1 / 86400); hh = int($1 % 86400 / 3600); m = int($1 % 3600 / 60);
	printf "%s%dh %dm", (d ? d "d " : ""), hh, m }' /proc/uptime)
loadavg=$(cut -d' ' -f1-3 /proc/loadavg)
starterr=$(cat /run/moraine/llama-start-error 2>/dev/null)

if [ "$running" = yes ] && [ "$healthy" = yes ]; then srv="running"; cls=ok
elif [ "$running" = yes ]; then srv="starting / loading model"; cls=warn
else srv="stopped"; cls=off; fi

render_head "$(hostname)"
[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
cat <<EOF
<main>
<section class="card wide" id="loadcard" style="display:none"><h2>Loading model <span id="loadmodel"></span></h2>
<progress id="loadbar" value="0" max="100"></progress>
<p class="hint" id="loadtxt"></p></section>
<section class="card"><h2>LLM server</h2><table>
<tr><th>Status</th><td class="$cls">$srv</td></tr>
<tr><th>Active profile</th><td>$(h "${active:-none}")</td></tr>
<tr><th>Start at boot</th><td>$boot</td></tr>
<tr><th>API</th><td><code>http://$(h "$host"):$port/v1</code></td></tr>
<tr><th>Server mode</th><td>$( if [ "$mode" = swap ]; then echo 'swap: <a href="http://'"$(h "$host")"':'"$port"'/ui" target="_blank">llama-swap</a> serves every profile; the request&#39;s <code>model</code> (a profile name) picks one'; else echo 'single: the active profile'; fi )$( [ "$mode" = swap ] && [ -n "$swaprun" ] && printf '<br><span class="hint">loaded now: %s</span>' "$(h "$swaprun")")</td></tr>
<tr><th>Engine</th><td>$( case $engine in q36) echo 'QuarkStar (q36-server)' ;; p36) echo 'PreonStar (p36-server)' ;; *) echo 'llama.cpp (llama-server)' ;; esac)</td></tr>
$( star "$engine" && echo '<tr><th>Anthropic API</th><td><code>http://'"$(h "$host")"':'"$port"'/v1/messages</code></td></tr>' || echo '<tr><th>Web chat</th><td><a href="http://'"$(h "$host")"':'"$port"'/" target="_blank">llama.cpp web UI</a> (if enabled in the profile)</td></tr>')
EOF
[ -n "$starterr" ] && printf '<tr><th>Last failure</th><td class="warn">%s</td></tr>\n' "$(h "$starterr")"
cat <<EOF
</table><div class="row">
<form class="i" method="post"><input type="hidden" name="action" value="$( [ "$running" = yes ] && echo stop || echo start )">
<button class="p">$( [ "$running" = yes ] && echo 'Stop &amp; unload model' || echo 'Start' )</button></form>
<form class="i" method="post"><input type="hidden" name="action" value="$( [ "$boot" = yes ] && echo boot-off || echo boot-on )">
<button>$( [ "$boot" = yes ] && echo "Don't start at boot" || echo 'Start at boot' )</button></form>
$( [ "$swap" = yes ] && printf '<form class="i" method="post" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="%s"><button>%s</button></form>' \
	"'$( [ "$mode" = swap ] && echo 'Serve only the active profile again?' || echo 'Serve every profile through llama-swap? A request for another profile unloads the running model and loads that one.')'" \
	"$( [ "$mode" = swap ] && echo mode-single || echo mode-swap)" "$( [ "$mode" = swap ] && echo 'Single-profile mode' || echo 'Swap mode (all profiles)')" )
</div></section>

<section class="card"><h2>GPU &amp; memory</h2><table>
EOF
if [ -n "$dev" ]; then
	cat <<EOF
<tr><th>VRAM</th><td>$(mibs "$vu") / $(mibs "$vt")<div class="bar"><i style="width:$(pct "$vu" "$vt")%"></i></div></td></tr>
<tr><th>GTT pool</th><td>$(mibs "$gu") / $(mibs "$gt")<div class="bar"><i style="width:$(pct "$gu" "$gt")%"></i></div></td></tr>
<tr><th>Temperature</th><td>${temp:-?}</td></tr>
<tr><th>Compute units</th><td>${cus:-?} (mode ${cumode:-?})</td></tr>
EOF
else
	echo '<tr><td colspan="2" class="warn">BC-250 GPU not found</td></tr>'
fi
cat <<EOF
<tr><th>System RAM</th><td>$memavail free of $memtotal</td></tr>
<tr><th>Uptime / load</th><td>$uptime &middot; $loadavg</td></tr>
</table></section>

<section class="card wide"><h2>Profiles</h2>
<table><tr><th></th><th>Profile</th><th>Model</th><th>Engine</th><th>Context</th><th>KV</th><th></th></tr>
EOF
"$MS" cli list 2>/dev/null | while IFS='|' read -r p model ctx kv act eng; do
	mark=; [ "$act" = 1 ] && mark='&#9679;'
	printf '<tr><td class="ok">%s</td><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td style="white-space:nowrap">' \
		"$mark" "$(h "$p")" "$(h "$model")" "$(engine_label "$eng")" "$ctx" "$kv"
	printf '<form class="i" method="post"><input type="hidden" name="action" value="activate"><input type="hidden" name="profile" value="%s"><button%s>%s</button></form> ' \
		"$(h "$p")" "$( [ "$act" = 1 ] || echo ' class="p"' )" "$( [ "$act" = 1 ] && echo Reload || echo Activate )"
	printf '<a class="btn" href="%s?page=profile&amp;name=%s">Edit</a> ' "$SELF" "$(h "$p")"
	printf '<form class="i" method="post" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="delete"><input type="hidden" name="profile" value="%s"><button>Delete</button></form></td></tr>\n' \
		"'Delete profile $(h "$p")? The model file is kept.'" "$(h "$p")"
done
cat <<EOF
</table>
<div class="row"><a class="btn p" href="$SELF?page=profile">New profile</a></div>
</section>

<section class="card wide"><h2>LLM server log (last 40 lines)</h2><pre>$(tail -n 40 "$LOG" 2>/dev/null | esc)</pre></section>

$(update_card)

<section class="card wide"><h2>System</h2>
<div class="row"><form class="i" method="post" onsubmit="return confirm('Reboot the box?')"><input type="hidden" name="action" value="reboot"><button>Reboot</button></form></div>
<p class="hint">This page refreshes every 15 seconds. Everything here is also in <code>moraine-setup</code> and <code>moraine-status</code>.</p>
</section>
</main>
EOF
cat <<'EOF'
<script>
let loading = false;
setTimeout(function refresh() {
	if (loading) { setTimeout(refresh, 15000); return; }
	location.replace(location.pathname);
}, 15000);

// model loading progress (boot, moraine-setup or this page): same data as
// the console progress bar, from /run/moraine/load-progress
async function progress() {
	try {
		const p = await (await fetch('?api=progress')).json();
		const card = document.getElementById('loadcard');
		if (p.active) {
			loading = true; card.style.display = '';
			document.getElementById('loadbar').value = p.pct || 0;
			document.getElementById('loadmodel').textContent = p.model || '';
			document.getElementById('loadtxt').textContent = (p.pct || 0) + '%  ' + p.phase + ': ' + p.detail;
		} else if (loading) {
			loading = false;
			location.replace(location.pathname + '?msg=' + encodeURIComponent(p.rc === '0' ? 'Model loaded: ' + p.model : 'Loading ' + p.model + ' ended: ' + p.phase + ' ' + p.detail));
			return;
		}
	} catch (e) {}
	setTimeout(progress, loading ? 1000 : 3000);
}
progress();

</script></body></html>
EOF
