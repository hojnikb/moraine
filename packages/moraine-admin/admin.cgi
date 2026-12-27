#!/bin/sh
# Moraine admin page. busybox httpd CGI, runs behind basic auth (user root).
# Pages: dashboard (default), profile editor (?page=profile), models
# (?page=hf), drives, hardware, system. The look is in ui.css (static, with
# all the themes), the shared script in ui.js.
# Profile logic comes from moraine-setup itself (sourced as a library), so
# the page and the menu tool build profiles exactly the same way.

MS=/usr/sbin/moraine-setup
LOG=/var/log/llama-server.log
ACTLOG=/run/moraine/admin-action.log
MODELS=/srv/models
SELF=/cgi-bin/admin
DLD=/usr/libexec/moraine/moraine-download
UPD=/usr/sbin/moraine-update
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
			""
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
	case $(kv "$st" status) in downloading|starting|checking|pruning|copying) [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null ;; *) return 1 ;; esac
}

if [ "$REQUEST_METHOD" = GET ]; then
	case $(field "$QUERY_STRING" api) in
	ping)
		json_head
		printf '{"boot":"%s","version":"%s","slot":"%s"}\n' "$(cat /proc/sys/kernel/random/boot_id)" \
			"$(sed -n 's/^VERSION_ID=//p' /etc/os-release)" "$("$UPD" status 2>/dev/null | sed -n 's/^slot=//p' | tr a-z A-Z)"
		exit 0 ;;
	update)
		json_head
		st=/run/moraine/update.state
		printf '{"status":"%s","message":"%s","progress":%s}\n' "$(jstr "$(kv $st status)")" "$(jstr "$(kv $st message)")" "$(kv $st progress | grep -xE '[0-9]+' || echo 0)"
		exit 0 ;;
	find)
		json_head
		"$FINDER" state 2>/dev/null | awk -F= '{ v[$1] = $2 } END { printf "{\"running\":%s,\"count\":%d}\n", (v["running"] == "yes" ? "true" : "false"), v["count"] }'
		exit 0 ;;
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
			case $(kv "$st" kind) in
			hfrepo|copy) have=$(kv "$st" have | tr -cd 0-9); : "${have:=0}" ;;   # many files: the job counts them
			*)	for x in $dd/$pat $dd/$pat.part; do
					[ -f "$x" ] && have=$((have + $(stat -c %s "$x")))
				done ;;
			esac
			tot=$(kv "$st" total | tr -cd 0-9); rate=$(kv "$st" rate | tr -cd 0-9); eta=$(kv "$st" eta | tr -cd 0-9)
			printf '%s{"name":"%s","dir":"%s","kind":"%s","repo":"%s","url":"%s","total":%s,"have":%s,"rate":%s,"eta":%s,"status":"%s","message":"%s","started":%s}' "$sep" \
				"$(jstr "$nm")" "$(jstr "$(pretty_dir "$dd")")" "$(jstr "$(kv "$st" kind)")" "$(jstr "$(kv "$st" repo)")" "$(jstr "$(kv "$st" url)")" \
				"${tot:-0}" "$have" "${rate:-0}" "${eta:-null}" \
				"$(jstr "$(kv "$st" status)")" "$(jstr "$(kv "$st" message)")" "$(kv "$st" started | tr -cd 0-9)"
			sep=,
		done
		echo ']'
		exit 0 ;;
	gpureport)
		printf 'HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
		moraine-gpu-report 2>&1
		exit 0 ;;
	job)
		# output of a background tool run (bench / speedtest / gputest)
		j=$(field "$QUERY_STRING" name)
		case $j in bench|speedtest|gputest) ;; *) reply "400 Bad Request" "bad job" ;; esac
		printf 'HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
		if [ -f "/run/moraine/$j.pid" ] && kill -0 "$(cat "/run/moraine/$j.pid")" 2>/dev/null; then echo "[running]"; else echo "[done]"; fi
		cat "/run/moraine/$j.txt" 2>/dev/null
		exit 0 ;;
	esac
fi

# ------------------------------------------------------ hardware page ---
render_hardware() {
	local mode mask fmap total vram gtt res fixed pts i f v gmin gmax thr rec se sh w tag
	render_head "Hardware" "Compute units, clocks and the memory pool of the GPU."
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	mode=$(cu_mode_current); mask=",$(mask_current),"
	fmap=$(factory_map)
	cat <<EOT
<main>
<section class="card wide"><h2>Compute units</h2>
<form method="post" action="$SELF">
<input type="hidden" name="action" value="sys-cu">
<div class="grid"><label class="pick"><input type="radio" name="cumode" value="0"$(chk "$mode" 0)><span><b>24 CU, stock</b><br><span class="hint">As the factory left it. Safe.</span></span></label>
<label class="pick"><input type="radio" name="cumode" value="3"$(chk "$mode" 3)><span><b>40 CU mode</b><br><span class="hint">All of them. More speed, more heat, more power.</span></span></label></div>
<p class="hint">Running now: $(dmesg 2>/dev/null | grep -o 'active_cu_number [0-9]*' | tail -n1 | awk '{print $2}') CUs, loaded mode $(cat /sys/module/amdgpu/parameters/bc250_cc_write_mode 2>/dev/null). Changes apply after a reboot.</p>
$( [ -n "$fmap" ] && printf '<pre>Factory layout (this boot):\n%s</pre>' "$(printf '%s' "$fmap" | esc)")
<details$( [ "$mask" != ",," ] && echo ' open')><summary>Disable individual WGPs (boards whose unlocked units are unstable)</summary>
<p class="hint">Tick WGPs to DISABLE (1 WGP = 2 CUs). Marked ones are unlocked by 40 CU mode, the rest came enabled. To find a bad one: disable one, reboot, run the GPU test, go on to the next. Uneven arrays cost speed: on one board 38 CUs ran at 90&nbsp;%, 36 and 32 at 85&nbsp;% of 40.</p><table><tr><th></th>
EOT
	w=0; while [ $w -lt 5 ]; do printf '<th>WGP %s</th>' "$w"; w=$((w + 1)); done; echo '</tr>'
	for se in 0 1; do for sh in 0 1; do
		printf '<tr><th>SE%s SH%s</th>' "$se" "$sh"
		w=0; while [ $w -lt 5 ]; do
			tag="$se.$sh.$w"
			case $mask in *",$tag,"*) c=' checked' ;; *) c= ;; esac
			printf '<td><input type="checkbox" name="wgp" value="%s"%s>%s</td>' "$tag" "$c" "$(wgp_stock $se $sh $w || echo ' <span class="hint">unlocked</span>')"
			w=$((w + 1))
		done
		echo '</tr>'
	done; done
	cat <<EOT
</table></details>
<div class="row"><button class="p">Save (reboot to apply)</button></div></form></section>

<section class="card wide"><h2>GPU test and report</h2>
<p class="hint">The test runs every active compute unit at full load and compares each result with the CPU&#39;s. A weak unit or too little voltage gives wrong numbers long before anything crashes. The LLM server is stopped while it runs. The report lists errors, heat and anything odd, also from before the last crash; it holds no names, addresses or prompts, so it can go into a bug report as it is.</p>
<div class="row"><form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="gputest"><select name="secs" style="width:auto"><option value="120">2 minutes</option><option value="600">10 minutes</option><option value="3600">1 hour</option></select> <button>Test the GPU</button></form>
<a class="btn" href="$SELF?api=gpureport" target="_blank">Open the report</a></div>
<pre id="job_gputest">$(cat /run/moraine/gputest.txt 2>/dev/null | esc)</pre></section>

<section class="card wide"><h2>Clocks and voltage</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-gov">
<p class="hint">Voltage/frequency points; the governor interpolates between them. A single point is a fixed clock that only drops when it gets too hot. Voltage must not drop as frequency rises; above 1000 mV is risky.</p>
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
<section class="card wide"><h2>Memory pool for the GPU (GTT)</h2>
<p class="hint">System RAM: $total MiB &middot; VRAM carve-out: $vram MiB &middot; GTT pool now: $gtt MiB. The pool is system RAM the GPU may use; the rest stays for Linux and the LLM server's CPU-side buffers.</p>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-gtt">
<div class="grid"><label class="pick"><input type="radio" name="gttmode" value="reserve"$( [ -z "$fixed" ] && echo ' checked')> All RAM except a reserve for Linux</label>
<label class="pick"><input type="radio" name="gttmode" value="fixed"$( [ -n "$fixed" ] && echo ' checked')> A fixed pool size</label></div>
<label>MiB (reserve 256-8192, or fixed size)</label><input type="number" name="gttval" value="${fixed:-${res:-1024}}">
<div class="row"><button class="p">Save (reboot to apply)</button></div></form></section>

<section class="card wide"><h2>Measure</h2>
<div class="row">
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="bench"><button>Benchmark active profile</button></form>
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="speedtest"><button>Drive read-speed test</button></form>

</div>
<p class="hint">Benchmark with the active profile's settings: llama-bench (prompt 512 + generate 128 tokens) for llama.cpp profiles, q36-bench / p36-bench (2K and 4K context) for QuarkStar / PreonStar profiles. The LLM server is stopped while it runs. Models in NVMe mode are measured with one request to the running server instead.</p>
<h3>Benchmark</h3><pre id="job_bench">$(cat /run/moraine/bench.txt 2>/dev/null | esc)</pre>
<h3>Drive speed</h3><pre id="job_speedtest">$(cat /run/moraine/speedtest.txt 2>/dev/null | esc)</pre>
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
poll('bench'); poll('speedtest'); poll('gputest');
</script></body></html>
EOT
	exit 0
}

# -------------------------------------------------------- system page ---
render_system() {
	local f
	render_head "System" "Updates, how this page looks, the password and the power button."
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	cat <<EOT
<main>
$(update_card)
<section class="card wide" id="appearance"><h2>Appearance</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-theme">
<p class="hint">For everyone who opens this page. Pick one to try it; Save keeps it.</p>
<div class="themes">$(theme_tiles)</div>
<details$(grep -qE '^(bg|fg|card|mut|line|acc|accfg|ok|warn|off|bad)=#|^(font|radius)=.|^size=1[^5]|^width=[wf]' "$THEME_FILE" 2>/dev/null && echo ' open')><summary>Fine-tune</summary>
<div class="grid">
<div><label>Font</label><select name="font" id="th_font">$(for f in "|the theme's own" "system|System sans-serif" "mono|Monospace" "serif|Serif" "rounded|Rounded"; do printf '<option value="%s"%s>%s</option>' "${f%%|*}" "$(sel "$(theme_get font)" "${f%%|*}")" "${f#*|}"; done)</select></div>
<div><label>Text size (px)</label><input type="number" name="size" id="th_size" min="12" max="20" value="$(theme_get size | grep -E '^[0-9]+$' || echo 15)"></div>
<div><label>Corner radius (px)</label><input type="number" name="radius" id="th_radius" min="0" max="20" value="$(theme_get radius)" placeholder="the theme's own"></div>
<div><label>Page width</label><select name="width" id="th_width">$(for f in "normal|Normal" "wide|Wide" "full|Full window"; do printf '<option value="%s"%s>%s</option>' "${f%%|*}" "$(sel "$(theme_get width)" "${f%%|*}")" "${f#*|}"; done)</select></div>
</div>
<h3>Colours</h3><p class="hint">Tick a colour to replace the theme's.</p>
<div class="grid">$(theme_color_inputs)</div></details>
<div class="row"><button class="p">Save</button>
<button type="submit" name="reset" value="1" onclick="return confirm('Back to the automatic theme, without changes?')">Reset</button></div>
</form></section>
<section class="card"><h2>Password</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="sys-passwd">
<p class="hint">For root: SSH, the console and this page.$( [ -e /etc/moraine/default-password ] && echo ' <b class="warn">It is still the default. The whole network knows it by now.</b>')</p>
<label>New password</label><input type="password" name="pw1" autocomplete="new-password">
<label>Repeat</label><input type="password" name="pw2" autocomplete="new-password">
<div class="row"><button class="p">Change password</button></div></form></section>
<section class="card"><h2>Power</h2>
<p class="hint">Up for $(up_time). Rebooting fixes everything except the prompt.</p>
<div class="row"><form class="i" method="post" action="$SELF" onsubmit="return confirm('Reboot the box?')"><input type="hidden" name="action" value="reboot"><button>Reboot</button></form>
<form class="i" method="post" action="$SELF" onsubmit="return confirm('Shut the board down? Only its power button can start it again.')"><input type="hidden" name="action" value="poweroff"><button>Shut down</button></form></div>
<p class="hint">Everything here is also in <code>moraine-setup</code>, for those who prefer their menus in 80 columns.</p></section>
</main>
<script>
const FONTS = { system: '$(font_stack system)', mono: '$(font_stack mono)', serif: '$(font_stack serif)', rounded: '$(font_stack rounded)' };
const KEYS = ['bg','fg','card','mut','line','acc','accfg','ok','warn','off','bad'];
// Live preview: the theme is an attribute, the fine-tuning inline properties
function themePreview() {
	const root = document.documentElement, g = id => document.getElementById(id), r = root.style;
	root.dataset.theme = (document.querySelector('[name=theme]:checked') || {}).value || 'auto';
	const set = (k, v) => v ? r.setProperty('--' + k, v) : r.removeProperty('--' + k);
	for (const k of KEYS) {
		const on = g('thc_' + k).checked;
		if (!on) {
			set(k, '');
			// show the theme's own colour in the picker (alpha dropped)
			const m = getComputedStyle(root).getPropertyValue('--' + k).trim().match(/^#([0-9a-f]{3,8})\$/i);
			if (m) g('thv_' + k).value = '#' + (m[1].length < 6 ? [...m[1].slice(0, 3)].map(c => c + c).join('') : m[1].slice(0, 6));
		} else set(k, g('thv_' + k).value);
	}
	set('font', FONTS[g('th_font').value]);
	set('size', (g('th_size').value || 15) + 'px');
	set('radius', g('th_radius').value === '' ? '' : g('th_radius').value + 'px');
	set('width', { normal: '1080px', wide: '1440px', full: '100vw' }[g('th_width').value]);
}
const ap = document.getElementById('appearance');
document.querySelectorAll('#appearance input[type=color]').forEach(e => e.addEventListener('input', () => { document.getElementById('thc_' + e.id.slice(4)).checked = true; }, true));
ap.addEventListener('input', themePreview); ap.addEventListener('change', themePreview);
themePreview();
</script></body></html>
EOT
	exit 0
}

up_time() {
	awk '{ d = int($1 / 86400); hh = int($1 % 86400 / 3600); m = int($1 % 3600 / 60)
		printf "%s%dh %dm", (d ? d "d " : ""), hh, m }' /proc/uptime
}

# Shown while the box restarts; ui.js moves on when the boot id has changed.
render_reboot() {
	render_head "Rebooting" "Back in a minute or two."
	cat <<EOT
<main><section class="card wide" id="reboot" data-boot="$(cat /proc/sys/kernel/random/boot_id)"><h2>The board is restarting</h2>
<progress></progress>
<p class="hint">This page moves on by itself as soon as the box answers again. If a new version doesn't come up within five minutes, switch the power off and on: the previous system starts.</p>
</section></main></body></html>
EOT
	exit 0
}

# -------------------------------------------------------- drives page ---
render_drives() {
	local auto=yes dev uuid label type bus size free mode mp note n
	grep -qx AUTOMOUNT=no /etc/moraine/drives.conf 2>/dev/null && auto=no
	"$DRIVES" mount >/dev/null 2>&1
	render_head "Drives" "Other disks in the box, mounted under /media. Models on them just work."
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	echo '<main>'
	"$DRIVES" list > "$TMP/drives" 2>/dev/null
	while IFS="$(printf '\t')" read -r dev uuid label type bus size free mode mp note; do
		[ "$label" = - ] && label=${dev#/dev/}
		n=$(cut -f3 "$MODEL_INDEX" 2>/dev/null | grep -cF "$mp/"); [ "$mp" = - ] && n=0
		printf '<section class="card"><h2>%s <span class="tag">%s</span> %s</h2><table>' "$(h "$label")" "$bus" \
			"$(case $mode in rw) echo '<span class="tag ok">writable</span>' ;; ro) echo '<span class="tag">read-only</span>' ;; off) echo '<span class="tag">not mounted</span>' ;; *) echo '<span class="tag">trouble</span>' ;; esac)"
		printf '<tr><th>Size</th><td>%s, %s%s</td></tr>' "$(hmib "$size")" "$type" "$(is_uint "$free" && echo ", $(hmib "$free") free")"
		[ "$mp" = - ] || printf '<tr><th>Folder</th><td><code>%s</code></td></tr><tr><th>Models</th><td>%s</td></tr>' "$(h "$mp")" \
			"$( [ "$n" -gt 0 ] && echo "<a href=\"$SELF?page=hf#Library\">$n found</a>" || echo "none found")"
		[ "$note" = - ] || printf '<tr><th>Note</th><td class="warn">%s</td></tr>' "$(h "$note")"
		echo '</table><div class="row">'
		[ "$uuid" = - ] || for m in "ro|Read-only|" "rw|Allow writing|Let downloads and copies go to this drive?" "off|Unmount|Unmount this drive and leave it alone from now on?"; do
			[ "${m%%|*}" = "$mode" ] && continue
			[ "$mode" = off ] && [ "${m%%|*}" = ro ] && m="ro|Mount|"
			q=${m##*|}; l=${m#*|}; l=${l%|*}
			printf '<form class="i" method="post" action="%s"%s><input type="hidden" name="action" value="drive"><input type="hidden" name="uuid" value="%s"><input type="hidden" name="mode" value="%s"><button>%s</button></form>' \
				"$SELF" "$( [ -n "$q" ] && printf ' onsubmit="return confirm(%s)"' "'$q'")" "$(h "$uuid")" "${m%%|*}" "$l"
		done
		echo '</div></section>'
	done < "$TMP/drives"
	[ -s "$TMP/drives" ] || echo '<section class="card wide empty"><b>Just the one disk</b>Plug in a USB drive or fit another SSD: it shows up here by itself, and any models on it in the library. Drives like company.</section>'
	cat <<EOT
<section class="card wide"><h2>This system's own disk</h2>
<table><tr><th>Models and home folders</th><td>$(df -Pm "$MODELS" | awk 'NR == 2 { printf "%.1f GiB free of %.1f GiB", $4 / 1024, $2 / 1024 }')</td></tr>
<tr><th>System slot</th><td>$(df -Pm / | awk 'NR == 2 { printf "%.1f GiB free of %.1f GiB", $4 / 1024, $2 / 1024 }')</td></tr></table>
<p class="hint"><code>/models</code> and <code>/home</code> are on the big data partition and survive system updates.</p></section>
<section class="card wide"><h2>Automatic mounting: $( [ $auto = yes ] && echo on || echo off)</h2>
<p class="hint">New drives are mounted read-only at boot and when they are plugged in; nothing on them is changed until you allow it. Boot partitions and the system partitions of other Moraine disks are left alone.</p>
<form class="row" method="post" action="$SELF"><input type="hidden" name="action" value="drive-auto"><button name="auto" value="$( [ $auto = yes ] && echo no || echo yes)">Turn $( [ $auto = yes ] && echo off || echo on)</button></form></section>
</main></body></html>
EOT
	exit 0
}

# Everything that can be loaded, wherever it is, with what to do about it.
library_card() {
	local p size real src n=0 running place
	running=$("$FINDER" state 2>/dev/null | sed -n 's/^running=//p')
	list_models > "$TMP/lib"
	# models under /root: found, but the engines can't read them there
	awk -F'\t' '$3 ~ "^/root/" { print $1 "\t" $2 }' "$MODEL_INDEX" 2>/dev/null >> "$TMP/lib"
	echo '<section class="card wide" data-tab="Library"><h2>Your models</h2>'
	if [ ! -s "$TMP/lib" ]; then
		echo '<div class="empty"><b>The shelf is empty</b>Get one under Download, or plug in a drive that has some. The board is patient; it used to wait for blocks.</div>'
	else
		echo '<table class="stack"><tr><th>Model</th><th>Size</th><th>Where</th><th></th></tr>'
		while IFS="$(printf '\t')" read -r p size; do
			real=$(readlink -f "$p"); src=$(awk -F'\t' -v p="$p" '$1 == p { print $4; exit }' "$MODEL_INDEX" 2>/dev/null)
			place=$(place_of "$p")
			case $src in ollama) place="$place, Ollama" ;; lmstudio) place="$place, LM Studio" ;; hf) place="$place, Hugging Face cache" ;; esac
			printf '<tr><td><b>%s</b><br><span class="hint">%s</span></td><td style="white-space:nowrap">%s</td><td>%s</td><td class="act">' \
				"$(h "$(model_label_bcq "$p")")" "$(h "$(pretty_dir "$(dirname "$real")")")" "$(hmib "$size")" "$(h "$place")"
			case $real in "$MODELS"/*|/data/models/*) ;; *)
				printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="model-copy"><input type="hidden" name="model" value="%s"><button>Copy to /models</button></form> ' \
					"$SELF" "'Copy this model ($(hmib "$size")) to /models? The original stays.'" "$(h "$p")" ;;
			esac
			case $real in /root/*) ;; *) printf '<a class="btn p" href="%s?page=profile&amp;model=%s">New profile</a>' "$SELF" "$(h "$p")" ;; esac
			echo '</td></tr>'
		done < "$TMP/lib"
		echo '</table>'
	fi
	cat <<EOT
<form class="row" method="post" action="$SELF"><input type="hidden" name="action" value="find-scan"><button>Search all drives again</button>
$( [ "$running" = yes ] && echo '<span class="hint" id="finding">Searching the drives ...</span>')</form>
<p class="hint">/models, home folders and every mounted drive are searched, including the folders of LM Studio, Ollama and the Hugging Face cache. A model can run from where it is; the M.2 drive is the fastest place for one that streams.</p></section>
EOT
}

# ------------------------------------------------- Hugging Face page ---
# The model files QuarkStar / PreonStar are made for (lists from moraine-setup).
engine_models_card() {   # q36|p36|llama|bc250
	local usb= list title
	[ "$1" = llama ] || engine_installed "$1" || return 0
	on_usb "$MODELS" && usb=1
	if [ "$1" = llama ]; then
		list=$LLAMA_MODELS
		echo '<details open><summary>For llama.cpp: Muse Glimmer 1.5</summary><p class="hint">llama.cpp is the default engine and runs nearly any GGUF that fits: search below for more. <b>Muse Glimmer 1.5 30B</b> does well on this board; its projector adds images and video.</p>'
	elif [ "$1" = bc250 ]; then
		list=$BC250_MODELS
		echo '<details open><summary>For llama.cpp-bc250: NemoChonk-Nano, Qwen3.8 Flash Next (bigger than memory)</summary><p class="hint"><a href="https://github.com/hojnikb/llama.cpp-bc250" target="_blank">llama.cpp-bc250</a> is the BC-250 fork of llama.cpp, meant for mixture-of-experts models bigger than this board&#39;s memory, such as Qwen3.8 Flash Next and NemoChonk-Nano. Their experts stay on the drive and stream into a GPU expert cache (NVMe mode). <b>NemoChonk-Nano-95B-A7B</b> (Mistral 5 Nano) with the IQ3_XXS file measured 28 tokens/s balanced and 18-21 quality on one board (with a second copy on a USB drive, which it finds by itself). <b>Qwen3.8 Flash Next</b> is 125B: weights plus a 28.8 GB n-gram part, 63 to 78 GiB in all; the fork measured ~16 tokens/s balanced with an IQ3_XXS file. Put them on the M.2 drive.</p>'
		[ -n "$usb" ] && echo '<div class="msg err">/models is on a USB drive: NVMe-mode models read experts for every token and would be very slow from here.</div>'
	elif [ "$1" = p36 ]; then
		list=$P36_MODELS
		echo '<details><summary>For PreonStar: Qwen4 BCQ, Inkling 2 Mini, Qwen3.x</summary><p class="hint">The files PreonStar is tuned for: Qwen4-35B-A3B and Inkling 2 Mini in its own BCQ format (a folder, made with <a href="https://github.com/Trecto34/bcq-quant" target="_blank">bcq-quant</a>; for Qwen4 the project measured ~1,000 tokens/s prefill and ~105 tokens/s generation, ~150 with MTP, on one BC-250), also as the ThinkingCap, abliterated and Unbound finetunes, or as APEX GGUFs (add the mtp-*.gguf for speculative decoding), Inkling 2 Mini as IsValorum APEX-I quants (~84 tokens/s), plus the Qwen3.6 / Qwen3.8 files it shares with QuarkStar. Other quants may not load in PreonStar (the GGUFs still work with llama.cpp). Qwen4 reads its 11 GB n-gram table from disk for every token: keep it on an NVMe/SATA SSD. Saved to /models.</p>'
	else
		list=$Q36_MODELS
		echo '<details><summary>For QuarkStar: Qwen4, Muse Glimmer, Flash Next, Inkling, Qwen3.x</summary><p class="hint">The files the QuarkStar engine is built for, with Muse Glimmer 1.5 (with its DFlash2 draft head for speculative decoding, ~1.3x faster, and a disk-streamed vision projector). Other quants of these models may not load in QuarkStar (they still work with llama.cpp). Saved to /models. The Q4 and Flash Next files are <b>read from disk while generating</b> (SSD streaming): they want a fast NVMe/SATA SSD.</p>'
		[ -n "$usb" ] && echo '<div class="msg err">/models is on a USB drive: the SSD-streaming models (Q4, Flash Next) and Qwen4 (n-gram table read per token) would be very slow from here.</div>'
	fi
	echo '<table class="stack">'
	printf '%s\n' "$list" | while IFS='|' read -r id url name size label; do
		printf '<tr><td><b>%s</b><br><span class="hint">%s</span></td><td>%s MiB</td><td>' "$(h "$label")" "$(h "$name")" "$size"
		if [ -e "$MODELS/$name" ]; then echo '<span class="ok">in /models</span>'
		else
			q="Download $(h "$name") ($size MiB) to /models?"
			case $id in q4|flash|qw4|bcq*|q4nano|q4micro|nc|ncud|ncom|fn[23]*) [ -n "$usb" ] && q="$q /models is on a USB drive: this model is read from disk while it generates and will be very slow." ;; esac
			printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="url-download"><input type="hidden" name="url" value="%s"><input type="hidden" name="name" value="%s"><input type="hidden" name="total" value="%s"><input type="hidden" name="dest" value="%s"><button class="p">Download</button></form>' \
				"$SELF" "'$q'" "$(h "$url")" "$(h "$name")" "$((size * 1048576))" "$MODELS"
		fi
		echo '</td></tr>'
	done
	echo '</table></details>'
}

# Vocabulary pruning: a background job in the downloads list.
prune_card() {
	[ -x /usr/bin/moraine-prune-vocab ] || return 0
	local p size
	cat <<EOT
<section class="card wide" data-tab="Shrink"><h2>Shrink a model's vocabulary</h2>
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
upd_kv() { printf '%s\n' "$1" | sed -n "s/^$2=//p" | head -n1; }
update_card() {
	[ -x "$UPD" ] || return 0
	local st lay ver slot other latest avail err job jm trial checked last
	st=$("$UPD" status 2>/dev/null)
	lay=$(upd_kv "$st" layout); ver=$(upd_kv "$st" version)
	echo '<section class="card wide" id="update"><h2>System update</h2>'
	if [ "$lay" != ab ]; then
		printf '<p class="hint">Moraine %s on this disk uses the single-system layout of 0.8 and older, so updates can&#39;t be installed here. Reflash once with Moraine 0.9 or newer (copy /etc/moraine and your models off first); from then on updates install from this page.</p></section>\n' "$(h "$ver")"
		return 0
	fi
	slot=$(upd_kv "$st" slot | tr a-z A-Z); other=$(upd_kv "$st" other_version)
	latest=$(upd_kv "$st" latest); avail=$(upd_kv "$st" available); err=$(upd_kv "$st" error)
	job=$(upd_kv "$st" job_status); jm=$(upd_kv "$st" job_message)
	trial=$(upd_kv "$st" trial); checked=$(upd_kv "$st" checked)
	last=$(upd_kv "$st" last_result)
	case $job:$last in
	done:*) printf '<div class="msg"><b>Moraine %s is installed and waiting.</b> Reboot to start it.<div class="row"><form class="i" method="post" action="%s"><input type="hidden" name="action" value="reboot"><button class="p">Reboot into Moraine %s</button></form></div></div>' "$(h "$(upd_kv "$st" job_version)")" "$SELF" "$(h "$(upd_kv "$st" job_version)")" ;;
	failed:*) printf '<div class="msg err">The update stopped: %s. Nothing on the running system was changed.</div>' "$(h "$jm")" ;;
	*:failed) printf '<div class="msg err">Moraine %s was installed but did not come up, so the board went back to this system. Your data is fine; see <code>moraine-update log</code>.</div>' "$(h "$(upd_kv "$st" last_version)")" ;;
	esac
	cat <<EOT
<div id="updjob" hidden><p id="updtxt"></p><progress id="updbar" max="100" value="0"></progress></div>
<table>
<tr><th>Running</th><td><b>Moraine $(h "$ver")</b> in system slot $slot$( [ "$last" = ok ] && printf ' <span class="hint">(updated %s)</span>' "$(date -d "@$(upd_kv "$st" last_time)" '+%Y-%m-%d' 2>/dev/null)")</td></tr>
<tr><th>Other slot</th><td>$( [ -n "$other" ] && echo "Moraine $(h "$other")" || echo 'empty, ready for the first update')</td></tr>
<tr><th>Latest release</th><td>$( [ -n "$latest" ] && echo "Moraine $(h "$latest")$( [ "$avail" = yes ] && echo ' <span class="tag acc">new</span>' || echo ' <span class="tag ok">up to date</span>')" || echo 'not checked yet')$( [ -n "$checked" ] && printf ' <span class="hint">checked %s</span>' "$(date -d "@$checked" '+%Y-%m-%d %H:%M' 2>/dev/null)")$( [ -n "$err" ] && printf '<br><span class="bad">%s</span>' "$(h "$err")")</td></tr>
$( tv=$(printf %s "$trial" | sed -n 's/.*[ ]version=\([^ ]*\).*/\1/p')
if [ -z "$trial" ]; then :
elif [ "$(printf %s "$trial" | sed -n 's/^slot=\([ab]\).*/\1/p' | tr a-z A-Z)" = "$slot" ]; then echo '<tr><th>Trial start</th><td>this one; it becomes the default in a moment</td></tr>'
else printf '<tr><th>Next boot</th><td>trial start of Moraine %s</td></tr>' "$(h "$tv")"; fi )
</table>
<div class="row">
EOT
	case $job in downloading|verifying|writing|configuring|starting) ;;
	done) echo '<span class="hint">The LLM server and everything else keep running until you reboot.</span>' ;;
	*)
		[ "$avail" = yes ] && printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="update-install"><button class="p">Install Moraine %s</button></form>\n' \
			"$SELF" "'Download Moraine $(h "$latest") and install it into the other system slot? The running system keeps running; a reboot starts the new one.'" "$(h "$latest")"
		printf '<form class="i" method="post" action="%s"><input type="hidden" name="action" value="update-check"><button%s>Check for updates</button></form>\n' "$SELF" "$( [ "$avail" = yes ] || echo ' class="p"')"
		# (not a system that just failed to start)
		[ -n "$other" ] && [ "$last:$(upd_kv "$st" last_version)" != "failed:$other" ] && printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="update-rollback"><button>Switch to Moraine %s</button></form>\n' \
			"$SELF" "'Start the other system slot (Moraine $(h "$other")) at the next reboot?'" "$(h "$other")" ;;
	esac
	cat <<EOT
</div>
<p class="hint">Releases come from <a href="https://github.com/$(h "$(sed -n 's/^UPDATE_REPO=//p' /etc/moraine/update.conf 2>/dev/null)")/releases" target="_blank">GitHub</a> and are installed next to the running system, with your settings, profiles, models and home folders. The new one gets one trial start; if it doesn't come up, a power cycle brings this one back.</p>
</section>
EOT
}

render_hf() {
	render_head "Models" "$(df -Pm "$MODELS" 2>/dev/null | awk 'NR==2 { printf "%.1f GiB free in /models", $4 / 1024 }')"
	[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
	cat <<EOT
<div class="card" id="dlcard" style="margin-top:14px" hidden><h2>Downloads and copies</h2><div id="dls"></div>
<form class="row" method="post" action="$SELF"><input type="hidden" name="action" value="hf-clear"><button>Clear finished</button><span class="hint">A failed download keeps its partial file: Retry resumes it, clearing deletes it.</span></form></div>
<div class="tabs" data-tabs></div>
<main>
$(library_card)
<section class="card wide" data-tab="Download"><h2>Recommended</h2>
<p class="hint">Files that suit this board, most of them tested on it by the engines' authors. Saved to /models.</p>
$(engine_models_card llama)
$(engine_models_card bc250)
$(engine_models_card q36)
$(engine_models_card p36)
</section>
<section class="card wide" data-tab="Download"><h2>Search Hugging Face</h2>
<p class="hint">Your browser does the searching, the board does the lifting. Downloads run in the background and can be resumed.</p>
<div class="row"><input type="text" id="q" placeholder="search, e.g. qwen3 8b, gemma 3, llama 3.2" style="flex:1" onkeydown="if(event.key==='Enter')search()">
<button class="p" onclick="search()">Search</button></div>
<div id="results"></div><div id="files"></div>
</section>
<section class="card wide" data-tab="Download"><h2>From a URL</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="url-download">
<p class="hint">Any direct http(s) link: a model, a vision projector, a LoRA, a dataset, an ISO you forgot to grab before leaving the house. <b>.gguf</b> files get the extra treatment: a split model fetches its other parts from the same folder (give the link to <code>...-00001-of-0000N.gguf</code>), and the file is checked when it lands. Hugging Face page links (<code>/blob/</code>) are converted to download links, and the saved token is sent only to huggingface.co.</p>
<div class="row"><input type="text" name="url" placeholder="https://example.com/files/model-Q4_K_M.gguf" style="flex:1" required></div>
<div class="row"><input type="text" name="name" placeholder="save as (optional, default: name from the URL)" style="flex:1"></div>
$(dest_picker url)
<div class="row"><button class="p">Download</button></div></form></section>
<section class="card wide" data-tab="Upload"><h2>Upload a file</h2>
<p class="hint">From this browser to the box, straight to disk in 32 MiB pieces; keep this page open until it finishes. GGUF models uploaded to /models are checked and rejected if llama.cpp can't load them.</p>
<div class="row"><input type="file" id="upfile"></div>
$(dest_picker up)
<div class="row"><button class="p" id="upbtn" onclick="upload()">Upload</button></div>
<progress id="upbar" value="0" max="100" style="display:none"></progress><p class="hint" id="upmsg"></p>
</section>
<section class="card wide" data-tab="Download"><h2>Hugging Face access token (optional)</h2>
<form method="post" action="$SELF"><input type="hidden" name="action" value="hf-token">
<p class="hint">Needed only for gated or private models. Stored root-only on the box and used only for downloads. $( [ -s /etc/moraine/hf-token ] && echo '<b>A token is saved.</b>' || echo 'No token saved.') Leave empty and save to remove.</p>
<input type="password" name="token" placeholder="hf_..." autocomplete="off"> <div class="row"><button>Save token</button></div></form></section>
$(prune_card)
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
		r.innerHTML = '<table class="stack"><tr><th>Repository</th><th>Downloads</th><th></th></tr>' + list.map(m =>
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
		f.innerHTML = '<h3>' + esc(repo) + '</h3>' + (rows.length ? '<table class="stack"><tr><th>File</th><th>Size</th><th></th></tr>' + rows.join('') + '</table>' : '<p class="hint">No GGUF files in this repository.</p>') +
			'<p class="hint">For most models the file size is roughly the GPU memory the weights need, plus KV cache and compute buffers. Mixture-of-experts models may be much bigger: their experts stream from the drive.</p>';
	} catch (e) { f.innerHTML = '<p class="bad">' + esc(e.message) + '</p>'; }
}
function dl(repo, file, size) {
	if (!confirm('Download ' + file + ' (' + mib(size) + ') to /models?')) return;
	const f = document.getElementById('dlf');
	f.repo.value = repo; f.file.value = file; f.total.value = size; f.submit();
}
const size = b => b >= 1073741824 ? (b / 1073741824).toFixed(1) + ' GiB' : mib(b);
const dur = s => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
	return h ? h + ' h ' + m + ' min' : m ? m + ' min ' + (s % 60) + ' s' : s + ' s'; };
const post = (action, name) => '<form class="i" method="post" action="/cgi-bin/admin"><input type="hidden" name="action" value="' + action +
	'"><input type="hidden" name="name" value="' + esc(name) + '"><button>' + (action === 'dl-cancel' ? 'Cancel' : 'Retry') + '</button></form>';
async function dls() {
	try {
		const a = await (await fetch('?api=downloads')).json();
		const d = document.getElementById('dls');
		document.getElementById('dlcard').hidden = !a.length;
		if (a.length) d.innerHTML = '<table class="stack">' + a.map(x => {
			const run = x.status === 'downloading' || x.status === 'starting' || x.status === 'pruning' || x.status === 'copying';
			const pct = x.total ? Math.min(100, x.have * 100 / x.total) : 0;
			let info = size(x.have) + (x.total ? ' / ' + size(x.total) + ' (' + pct.toFixed(1) + ' %)' : ' (size not known yet)');
			if (run) {
				const left = x.rate > 0 && x.eta !== null ? '<b>about ' + dur(x.eta) + ' left</b>' : x.total > x.have ? 'working out the time left' : '';
				const speed = x.rate > 0 ? (x.rate / 1048576).toFixed(1) + ' MiB/s' : '';
				if (left || speed) info += '<br>' + [left, speed].filter(Boolean).join(', ');
			}
			else if (x.status === 'done' && x.started) info += '<br>finished';
			const bar = run && !x.total ? '<progress></progress>' : '<progress value="' + (x.status === 'done' ? 100 : pct) + '" max="100"></progress>';
			const cls = x.status === 'done' ? 'ok' : run || x.status === 'checking' ? 'warn' : 'bad';
			return '<tr><td><b>' + esc(x.name) + '</b><br><span class="hint">' + esc(x.kind === 'url' ? x.url : x.kind === 'copy' ? 'from ' + x.url : x.kind === 'prune' ? x.repo + ' from ' + x.url : x.repo) + '<br>&rarr; ' + esc(x.dir || '/models') + '</span></td><td style="width:45%">' + bar +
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
hidden_common() {   # what every engine has
	local i
	for i in engine:M_ENGINE kv:M_KV ctx:M_CTX port:M_PORT extra:M_EXTRA; do
		printf '<input type="hidden" name="%s" value="%s">' "${i%%:*}" "$(h "$(eval "printf %s \"\$${i#*:}\"")")"
	done
	echo
}

# Same rules as the moraine-setup wizard. Prints the first problem.
validate_state() {
	VERR=
	profile_valid_name "$P_NAME" || { VERR="Profile name: letters, digits, dot, dash, underscore (max 40)."; return; }
	case $M_PATH in "$MODELS"/*.gguf|"$MODELS"/*.GGUF|/models/*.gguf|/media/*.[Gg][Gg][Uu][Ff]|/mnt/*.[Gg][Gg][Uu][Ff]|/home/*.[Gg][Gg][Uu][Ff]) ;;
		"$MODELS"/?*|/models/?*|/media/?*|/mnt/?*|/home/?*) is_bcq "$M_PATH" || { VERR="Choose a model."; return; } ;;
		*) VERR="Choose a model."; return ;; esac
	case $M_PATH in *..*) VERR="Choose a model."; return ;; esac
	model_exists "$M_PATH" || { VERR="Model file not found: $M_PATH"; return; }
	if is_bcq "$M_PATH" && [ "$M_ENGINE" != p36 ]; then VERR="A BCQ model folder runs only on PreonStar."; return; fi
	if star; then
		model_meta "$M_PATH"
		if ! star_ok; then
			if [ "$M_ENGINE" = p36 ]; then VERR="PreonStar can't run this model (Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen4-35B-A3B and Inkling 2 Mini only)."
			elif [ "$(q36_model_kind)" = nemochonk ]; then VERR="NemoChonk-Nano runs on llama.cpp-bc250 (NVMe mode) only."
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
	model_meta "$M_PATH"
	# mainline or the fork; the fork whenever the model needs NVMe mode
	engine_set "$( [ "$M_ENGINE" = bc250 ] && echo bc250 || echo llama)"
	if [ "$MI_ARCH" = nemochonk ] && ! nvme; then VERR="NemoChonk-Nano needs llama.cpp-bc250, which is not installed."; return; fi
	if nvme; then
		# NVMe mode: the preset sets KV, batch and context cap
		# (the preset also sets the batch; the editor shows no fields for them)
		M_KV=q8_0/q8_0 M_NP=1 M_FA=on
		{ is_uint "$M_UB" && [ "$M_UB" -ge 32 ]; } || M_UB=512
		case $M_LM in dio|none|mmap) ;; *) M_LM=dio ;; esac
		case $M_PRESET in fast|balanced|quality|quality-fast|quality-exact) ;; *) M_PRESET=balanced ;; esac
		case $M_MOEWARM in on|off) ;; *) M_MOEWARM=on ;; esac
		[ "$M_CTX" = 0 ] && M_CTX=auto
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
# name|label|note; the colours are in ui.css
THEMES='auto|Automatic|light or dark, like your browser
aurora|Aurora|northern lights, glass
alpenglow|Alpenglow|last light on the ridge
nightshift|Night shift|neon, 1986 or so
obsidian|Obsidian|black glass, one lamp
porcelain|Porcelain|white glaze, soft shadows
blueprint|Blueprint|drawing paper
glacier|Glacier|blue ice
light|Moraine light|
dark|Moraine dark|
till|Glacial till|warm stone
nord|Nord|
solarized|Solarized|
paper|Paper|sepia and serifs
terminal|Terminal|green phosphor
contrast|High contrast|'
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
# The saved fine-tuning, as inline properties of <html>
theme_style() {
	local v k
	for k in $THEME_VARS; do
		v=$(theme_get "$k")
		case $v in '#'[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) printf '%s' "--$k:$v;" ;; esac
	done
	v=$(theme_get font); [ -n "$v" ] && printf '%s' "--font:$(font_stack "$v" | tr '"' "'");"
	v=$(theme_get size); is_uint "$v" && [ "$v" -ge 12 ] && [ "$v" -le 20 ] && printf '%s' "--size:${v}px;"
	v=$(theme_get radius); is_uint "$v" && [ "$v" -le 20 ] && printf '%s' "--radius:${v}px;"
	case $(theme_get width) in wide) printf '%s' '--width:1440px;' ;; full) printf '%s' '--width:100vw;' ;; esac
}
theme_name() { local t; t=$(theme_get THEME); [ -n "$(theme_row "${t:-auto}")" ] && echo "${t:-auto}" || echo auto; }
theme_tiles() {
	local cur
	cur=$(theme_name)
	printf '%s\n' "$THEMES" | while IFS='|' read -r n label note; do
		printf '<label><input type="radio" name="theme" value="%s"%s><span data-theme="%s"></span></label>' "$n" "$(chk "$cur" "$n")" "$n" |
			sed "s#</label>#<div class=\"tn\"><b>$(h "$label")</b><small>$(h "$note")</small></div></label>#"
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
navcur() {   # highlight the current page
	local p
	p=$(field "$QUERY_STRING" page); case $p in ''|profile) p=status ;; esac
	[ "$p" = "$1" ] && echo ' cur" aria-current="page'
}

render_head() {   # title [subtitle]
	local ver
	ver=$(sed -n 's/^VERSION_ID=//p' /etc/os-release)
	printf 'Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'
	cat <<EOF
<!DOCTYPE html>
<html lang="en" data-theme="$(theme_name)" style="$(theme_style)"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$(h "$1") - Moraine</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 34 34'%3E%3Cpath fill='%2338a3c8' d='M2 27 12 8l6 10 4-6 10 15z'/%3E%3Ccircle fill='%23f0a847' cx='25.500' cy='7' r='3.200'/%3E%3C/svg%3E">
<link rel="stylesheet" href="/ui.css?v=$ver"><script defer src="/ui.js?v=$ver"></script></head><body>
<header class="side"><a class="brand" href="$SELF"><span>Moraine<small>$(h "$ver") on $(hostname | esc)</small></span></a>
<nav><a class="n-home$(navcur status)" href="$SELF">Dashboard</a><a class="n-models$(navcur hf)" href="$SELF?page=hf">Models</a><a class="n-drives$(navcur drives)" href="$SELF?page=drives">Drives</a><a class="n-hw$(navcur hardware)" href="$SELF?page=hardware">Hardware</a><a class="n-sys$(navcur system)" href="$SELF?page=system">System$(grep -qx available=yes /var/lib/moraine/update-check 2>/dev/null && echo '<b>update</b>')</a></nav>
<p class="quip">$(h "$(cat /run/moraine/quip 2>/dev/null)")</p></header>
<div class="page"><div class="top"><h1>$(h "$1")</h1>$( [ -n "$2" ] && printf '<p>%s</p>' "$(h "$2")")</div>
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
</select><p class="hint">$( [ -n "$ink" ] && echo "Only 8 of Inkling's 48 looped layers keep a full-length KV cache (the rest use a 1024-token window), so long contexts stay small." || { [ "$(q36_model_kind)" = muse ] && echo "39 of Muse Glimmer's 52 layers use a 2048-token window, so long contexts stay small." || echo "Only every 4th layer keeps a KV cache, so even long contexts stay small."; })</p></div>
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
<h2 style="margin-top:20px">Server</h2><div class="grid">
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
		if [ "$kv" -le "$avail" ]; then fit="fits"; else fit="over budget"; fi
		[ "$ctx" = "$M_CTX" ] && found=1
		printf '<option value="%s"%s>%s - KV %s MiB - %s</option>\n' "$ctx" "$(sel "$ctx" "$M_CTX")" "$ctx" "$kv" "$fit"
	done
	custom=; [ -z "$found" ] && custom=$M_CTX
	cat <<EOF
<option value="custom"$( [ -n "$custom" ] && echo ' selected')>Custom...</option>
</select><input type="number" name="ctx_custom" min="512" placeholder="custom size" value="$custom" style="margin-top:4px">$( [ -z "$ink" ] && [ "$(q36_model_kind)" != muse ] && echo '<p class="hint">"Think Max" requests need at least 98304.</p>')</div>
$( if [ -n "$ink" ]; then echo '<input type="hidden" name="q_mtp" value="off">'; else cat <<EOM
<div><label>Speculative decoding (MTP)</label><select name="q_mtp"><option value="off"$(sel "$Q_MTP" off)>off</option><option value="on"$(sel "$Q_MTP" on)>on - faster replies</option></select><p class="hint">$( if [ "$(q36_model_kind)" = qwen4 ]; then
	if [ -n "$MI_BCQ" ]; then echo "Uses the BCQ folder's mtp.safetensors (draft 5, PreonStar's setting)."
	elif [ "$M_ENGINE" = p36 ]; then m=$(mtp_for "$M_PATH"); [ -n "$m" ] && echo "Uses $(h "$(basename "$m")") from the model's folder." || echo "<b>No mtp-*.gguf next to the model</b>: download it from the PreonStar list, or this stays off."
	else echo "Uses the draft head inside unsloth's Qwen4 GGUF (draft 2)."; fi
elif [ "$(q36_model_kind)" = muse ]; then m=$(muse_draft_for "$M_PATH"); [ -n "$m" ] && echo "Uses $(h "$(basename "$m")") from the model's folder." || echo "<b>No DFlash2 head next to the model</b>: download it from the QuarkStar list, or this stays off."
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
<div><label>Disk KV cache</label><select name="q_kvdisk"><option value=""$(sel "$Q_KVDISK" "")>off</option><option value="2048"$(sel "$Q_KVDISK" 2048)>on, up to 2 GiB</option><option value="4096"$(sel "$Q_KVDISK" 4096)>on, up to 4 GiB</option><option value="8192"$(sel "$Q_KVDISK" 8192)>on, up to 8 GiB</option></select><p class="hint">Saves conversation state to disk so resent long prompts (coding agents) aren't processed again. Kept on the data partition.</p></div>
</div>
<h2 style="margin-top:20px">Server</h2><div class="grid">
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
	# the list says /models; older profiles may say /srv/models
	case $M_PATH in "$MODELS"/.found/*) ;; "$MODELS"/*) [ -e /models ] && M_PATH=/models/${M_PATH#"$MODELS"/} ;; esac
	budget=$(gpu_budget_mib)
	render_head "$( [ -n "$orig" ] && echo "Profile $orig" || echo "New profile")" "A model with all its settings."
	[ -n "$err" ] && printf '<div class="msg err">%s</div>\n' "$(h "$err")"
	cat <<EOF
<main><section class="card wide"><h2>Model</h2>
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
</select><p class="hint">From /models and every other drive. More under <a href="$SELF?page=hf">Models</a>.</p></div>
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
		if [ -n "$MI_BCQ" ]; then
			echo '<input type="hidden" name="engine" value="p36">'
		else
			cat <<EOF
<div class="grid"><div style="grid-column:1/-1"><label>Inference engine</label><select name="engine" onchange="this.form.elements['do'][0].click()">
$(nvme_candidate && bc250_installed || echo "<option value=\"llama\"$(sel "$M_ENGINE" llama)>llama.cpp - the default: any GGUF, all options</option>")
$(bc250_installed && echo "<option value=\"bc250\"$(sel "$M_ENGINE" bc250)>$(nvme_candidate && echo "llama.cpp-bc250 - NVMe mode, made for models this size" || echo "llama.cpp-bc250 - fork, meant for bigger MoE models")</option>")
$(star_ok q36 && echo "<option value=\"q36\"$(sel "$M_ENGINE" q36)>QuarkStar - $( [ "$(q36_model_kind)" = flash ] && echo "SSD streaming" || echo "built for this model family, faster")</option>")
$(star_ok p36 && echo "<option value=\"p36\"$(sel "$M_ENGINE" p36)>PreonStar - QuarkStar fork, BC-250 tuned$( [ "$(q36_model_kind)" = inkling ] && echo ', fastest for Inkling')</option>")
</select>
$( if [ "$M_ENGINE" = bc250 ] && ! nvme; then
	echo '<div class="msg">llama.cpp-bc250 is meant for bigger mixture-of-experts models, such as Qwen3.8 Flash Next and NemoChonk-Nano, that don&#39;t fit in memory. This one fits: plain llama.cpp is newer and the better pick, unless you want to compare.</div>'
elif [ "$M_ENGINE" = llama ] && bc250_installed; then
	echo '<p class="hint">llama.cpp-bc250 is the BC-250 fork, meant for bigger mixture-of-experts models such as Qwen3.8 Flash Next and NemoChonk-Nano. Moraine picks it by itself when a model needs it.</p>'
fi )
$( if star_ok q36 || star_ok p36; then cat <<EOX
<p class="hint">QuarkStar and PreonStar are dedicated engines for a few model families (Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen4-35B-A3B, Inkling 2 Mini; QuarkStar also Flash Next and Muse Glimmer 1.5; PreonStar also BCQ folders), tuned on the BC-250. Only the projects' release files are guaranteed to load; API keys on PreonStar (and in swap mode), no web chat. Alpha software.$( [ "$(q36_model_kind)" = qwen4 ] && echo ' Qwen4: PreonStar is the fastest (BCQ folders run only there); every engine reads the 11 GB n-gram table from disk per token, so keep the model on an SSD.')</p>
EOX
fi )</div></div>
EOF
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
<div class="msg">This runs on llama.cpp-bc250, the fork made for models like it, in NVMe mode: all $(hmib "$(model_size_mib "$M_PATH")") of this mixture-of-experts model run on this board. Every layer is on the GPU; the routed experts stay on the drive and are fetched into a GPU expert cache when a token asks for them.$(on_usb "$M_PATH" && echo ' <b>This copy is on a USB drive: expect several times the speed from the M.2 drive.</b>')</div>
<div class="grid">
<div><label>Preset</label><select name="preset">
<option value="balanced"$(sel "$M_PRESET" balanced)>balanced - default, cached understudies for experts on disk</option>
<option value="quality-fast"$(sel "$M_PRESET" quality-fast)>quality-fast - quality, with more understudies</option>
<option value="quality"$(sel "$M_PRESET" quality)>quality - closer to the full model</option>
<option value="quality-exact"$(sel "$M_PRESET" quality-exact)>quality-exact - the router's own experts, slowest</option>
<option value="fast"$(sel "$M_PRESET" fast)>fast - 3 experts per token</option>
</select><p class="hint">Measured on a board, tokens/s: NemoChonk IQ3_XXS 28 balanced, 25 quality-fast, 18-21 quality; Flash Next ~16 balanced, 10-13 quality.</p></div>
<div><label>Context (tokens, 0 = preset cap)</label><input type="number" name="ctx" min="0" value="$( [ "$M_CTX" = auto ] && echo 0 || h "$M_CTX")"><p class="hint">The cap is 64K for NemoChonk; for Flash Next 32K, 64K with quality. More is honored, at the expert cache's expense.</p></div>
<div><label>Warm start</label><select name="moewarm"><option value="on"$(sel "$M_MOEWARM" on)>on - while nobody is asking anything</option><option value="off"$(sel "$M_MOEWARM" off)>off</option></select><p class="hint">Reads back the experts that were cached last time, for a quicker first reply.</p></div>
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
			if [ "$A_nkvo" = on ] || [ "$kv" -le "$avail" ]; then fit="fits"; else fit="over budget"; fi
			[ "$ctx" = "$M_CTX" ] && found=1
			printf '<option value="%s"%s>%s - KV %s MiB - %s</option>\n' "$ctx" "$(sel "$ctx" "$M_CTX")" "$ctx" "$kv" "$fit"
		done
		custom=; [ -z "$found" ] && [ "$M_CTX" != auto ] && custom=$M_CTX
		cat <<EOF
<option value="custom"$( [ -n "$custom" ] && echo ' selected')>Custom...</option>
</select><input type="number" name="ctx_custom" min="512" placeholder="custom size" value="$custom" style="margin-top:4px"></div>
<div><label>Reasoning (thinking models)</label><select name="reason">
<option value="auto"$(sel "$M_REASON" auto)>model default</option><option value="on"$(sel "$M_REASON" on)>always think</option><option value="off"$(sel "$M_REASON" off)>never think</option>
</select></div>
</div>
<details$( { [ "$M_UB" != 512 ] || [ "$M_NP" != 1 ] || [ "$M_FA" != on ] || [ -n "$M_CTXCP" ]; } && echo ' open')><summary>Speed and loading</summary><div class="grid">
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
EOF
		if [ -n "$MI_SWA" ] || [ -n "$MI_FAI" ] || [ -n "$MI_SSM" ] || echo "$MI_KVH" | grep -q ','; then
			cat <<EOF
<div><label>Context checkpoints</label><input type="number" name="ctxcp" min="0" value="$(h "$M_CTXCP")" placeholder="32 (default)"><p class="hint">Sliding-window/hybrid model: checkpoints live in system RAM. Fewer = less RAM.</p></div>
EOF
		fi
		echo '</div></details><div>'
		fi   # nvme
		cat <<EOF
</div>
<h2 style="margin-top:20px">Server</h2><div class="grid">
<div><label>Port</label><input type="number" name="port" min="1" max="65535" value="$(h "$M_PORT")"></div>
<div><label>Alias (model name for clients)</label><input type="text" name="alias" value="$(h "${M_ALIAS:-$(model_label "$M_PATH")}")"></div>
<div><label>API key</label><input type="text" name="apikey" placeholder="none" value="$(h "$M_APIKEY")" autocomplete="off"></div>
<div><label>Temperature</label><input type="text" placeholder="model default" name="temp" value="$(h "$M_TEMP")"></div>
<div><label>llama.cpp web chat UI</label><select name="webui"><option value="off"$(sel "$M_WEBUI" off)>off - API only</option><option value="on"$(sel "$M_WEBUI" on)>on (~3 MB RAM while used, no GPU memory)</option></select></div>
<div><label>Extra arguments</label><input type="text" name="extra" value="$(h "$M_EXTRA")"></div>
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
<h2 style="margin-top:20px">Memory</h2>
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
<h2 style="margin-top:20px">Memory estimate</h2>
<table><tr><th>Weights</th><td>$model MiB</td></tr>
$( [ "$mm" -gt 0 ] && printf '<tr><th>Vision projector</th><td>%s MiB</td></tr>' "$mm")
<tr><th>KV cache</th><td>$(h "$kvs")</td></tr>
<tr><th>Compute buffers</th><td>~$cmp MiB$( star && echo " ($(engine_label) graph, rough)")</td></tr>
<tr><th>Total / GPU memory</th><td class="$cls"><b>$tot MiB</b> of $budget MiB$( [ "$cls" = bad ] && echo ' - over budget')</td></tr></table>
<p class="hint">Estimates; the server log shows the real allocations$( star && echo ' (QuarkStar/PreonStar: the "context buffers" line)')$( star && [ "$Q_SSD" = on ] && echo '. With SSD streaming only part of the weights stays in memory; the weights figure is a rough third of the file')$( star && [ "$(q36_model_kind)" = moe ] && [ "$Q_MTP" != on ] && [ "$MI_LAYERS" = 41 ] && echo '. The MTP head (~318 MiB) stays on disk unless speculative decoding is on'). Press "Update estimate" after changing settings.</p>
EOF
		fi
	else
		# no model, so no settings to show: keep them for when one is picked
		hidden_llama
		hidden_q36
		hidden_common
	fi
	cat <<EOF
<div class="row" style="margin-top:20px">
<button name="do" value="estimate">Update estimate</button>
<button name="do" value="save">Save</button>
<button name="do" value="activate" class="p">Save and run</button>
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
	# from the library: this model, with the defaults for it
	pre=$(field "$QUERY_STRING" model)
	if [ -n "$pre" ] && list_models | cut -f1 | grep -qxF "$pre"; then
		M_PATH=$pre
		if on_usb "$M_PATH"; then M_LM=none; fi
		M_ALIAS=$(model_label "$M_PATH")
		is_bcq "$M_PATH" && M_ENGINE=p36
		model_meta "$M_PATH" && engine_set "$M_ENGINE"
		P_NAME=$(profile_unique_name "$(printf %s "$M_ALIAS" | cut -c1-36)")
	fi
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
		case $src in "$MODELS"/*.gguf|/models/*.gguf|/media/*.gguf|/mnt/*.gguf|/home/*.gguf) ;; *) redirect "Choose a model" hf ;; esac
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
			copy)  setsid "$DLD" copy "$a1" </dev/null >/dev/null 2>&1 & ;;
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
			downloading|starting|checking|pruning|copying) ;;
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
		case $m in 0|3) ;; *) redirect "Invalid CU mode" hardware ;; esac
		if grep -q '^options amdgpu .*bc250_cc_write_mode=' "$CU_CONF" 2>/dev/null; then
			sed -i "s/bc250_cc_write_mode=[0-9]*/bc250_cc_write_mode=$m/" "$CU_CONF"
		else
			echo "options amdgpu bc250_cc_write_mode=$m" >> "$CU_CONF"
		fi
		list=$(printf '%s' "$body" | tr '&' '\n' | sed -n 's/^wgp=//p' | sed 's/%2E/./g; s/%2e/./g' | grep -E '^[01]\.[01]\.[0-4]$' | tr '\n' ',' | sed 's/,$//')
		for sa in 0.0 0.1 1.0 1.1; do
			[ "$(echo "$list" | tr ',' '\n' | grep -c "^$sa\.")" -ge 5 ] && redirect "Refusing to disable all 5 WGPs of shader array $sa" hardware
		done
		if [ -n "$list" ]; then
			printf '# Written by the Moraine admin page. Format SE.SH.WGP (1 WGP = 2 CUs).\noptions amdgpu disable_cu=%s\n' "$list" > "$MASK_CONF"
		else
			rm -f "$MASK_CONF"
		fi
		moraine-gpulog note "settings: CU mode $m, masked WGPs ${list:-none} from the next boot"
		redirect "Saved: $( [ "$m" = 3 ] && echo '40 CU mode' || echo 'stock 24 CU')$( [ -n "$list" ] && echo ", disabled WGPs $list"). Reboot to apply" hardware ;;
	sys-gov)
		pts=$TMP/pts; : > "$pts"
		i=0
		while [ $i -lt 12 ]; do
			f=$(field "$body" "f$i"); v=$(field "$body" "v$i")
			if [ -n "$f$v" ]; then
				is_uint "$f" && is_uint "$v" || redirect "Governor: frequency and voltage must be whole numbers" hardware
				echo "$f $v" >> "$pts"
			fi
			i=$((i + 1))
		done
		sort -n "$pts" -o "$pts"
		mn=$(field "$body" gmin); mx=$(field "$body" gmax); thr=$(field "$body" thr); rec=$(field "$body" rec)
		is_uint "$mn" && is_uint "$mx" && [ "$mn" -le "$mx" ] || redirect "Governor: need min <= max clock" hardware
		is_uint "$thr" && is_uint "$rec" && [ "$rec" -lt "$thr" ] && [ "$thr" -le 100 ] || redirect "Governor: need recover < throttle <= 100" hardware
		err=$(gov_validate "$pts" | head -n1)
		[ -n "$err" ] && redirect "Governor: $err" hardware
		top=$(tail -n1 "$pts" | cut -d' ' -f1)
		[ "$mx" -gt "$top" ] && redirect "Governor: max clock $mx MHz is above the highest point ($top MHz)" hardware
		gov_write "$pts" "$mn" "$mx" "$thr" "$rec"
		if gov_restart; then redirect "Governor settings saved and applied" hardware
		else cp -p "$GOV_CONF.bak" "$GOV_CONF"; gov_restart; redirect "The governor did not start with these settings; previous settings restored" hardware; fi ;;
	sys-gtt)
		gm=$(field "$body" gttmode); gv=$(field "$body" gttval)
		total=$(awk '/^MemTotal:/ { print int($2/1024) }' /proc/meminfo)
		is_uint "$gv" || redirect "GTT: enter a number of MiB" hardware
		if [ "$gm" = fixed ]; then
			[ "$gv" -ge 1024 ] && [ "$gv" -le $((total - 256)) ] || redirect "GTT: fixed size must be 1024-$((total - 256)) MiB" hardware
			printf '# Written by the Moraine admin page.\nGTT_RESERVE_MB="1024"\nGTT_MB="%s"\n' "$gv" > "$GTT_CONF"
		else
			[ "$gv" -ge 256 ] && [ "$gv" -le 8192 ] || redirect "GTT: reserve must be 256-8192 MiB" hardware
			printf '# Written by the Moraine admin page.\nGTT_RESERVE_MB="%s"\nGTT_MB=""\n' "$gv" > "$GTT_CONF"
		fi
		redirect "GTT pool setting saved. Reboot to apply" hardware ;;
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
	bench|speedtest|gputest)
		if [ -f "/run/moraine/$action.pid" ] && kill -0 "$(cat "/run/moraine/$action.pid")" 2>/dev/null; then
			redirect "$action is already running" hardware
		fi
		secs=$(field "$body" secs); case $secs in 120|600|3600) ;; *) secs=120 ;; esac
		( "$MS" cli "$action" "$secs" > "/run/moraine/$action.txt" 2>&1 </dev/null & echo $! > "/run/moraine/$action.pid" )
		[ "$action" = gputest ] && redirect "GPU test started ($((secs / 60)) minutes; the server is stopped meanwhile)" hardware
		redirect "$( [ "$action" = bench ] && echo 'Benchmark started (1-3 minutes; the server is stopped meanwhile)' || echo 'Drive speed test started')" hardware ;;
	update-check)
		"$UPD" check >/dev/null 2>&1
		redirect "Asked GitHub for the latest release" system ;;
	update-install)
		if err=$("$UPD" install 2>&1); then redirect "The update is under way. The LLM server keeps running meanwhile" system
		else redirect "Update not started: $(printf %s "$err" | tail -n1)" system; fi ;;
	update-rollback)
		if err=$("$UPD" rollback 2>&1); then redirect "$(printf %s "$err" | tail -n1)" system
		else redirect "Not changed: $(printf %s "$err" | tail -n1)" system; fi ;;
	reboot)
		( sleep 2; reboot ) >/dev/null 2>&1 </dev/null &
		render_reboot ;;
	poweroff)
		( sleep 2; poweroff ) >/dev/null 2>&1 </dev/null &
		redirect "Shutting down. Good night" system ;;
	drive)
		u=$(field "$body" uuid); m=$(field "$body" mode)
		case $m in ro|rw|off) ;; *) redirect "Unknown drive setting" drives ;; esac
		if err=$("$DRIVES" "$m" "$u" 2>&1); then redirect "Drive setting saved" drives
		else redirect "$(printf %s "$err" | tail -n1)" drives; fi ;;
	drive-auto)
		"$DRIVES" auto "$( [ "$(field "$body" auto)" = no ] && echo no || echo yes)" >/dev/null 2>&1
		redirect "Automatic mounting changed" drives ;;
	find-scan)
		"$DRIVES" mount >/dev/null 2>&1
		setsid "$FINDER" scan </dev/null >/dev/null 2>&1 &
		sleep 1
		redirect "Searching the drives for models" hf ;;
	model-copy)
		src=$(field "$body" model)
		awk -F'\t' -v p="$src" '$1 == p { f = 1 } END { exit !f }' "$MODEL_INDEX" 2>/dev/null || redirect "Model not found, search the drives again" hf
		nm=$(basename "$src")
		dl_busy "$nm" && redirect "$nm is already being copied" hf
		[ -e "$MODELS/$nm" ] && redirect "$nm exists in /models already" hf
		setsid "$DLD" copy "$src" </dev/null >/dev/null 2>&1 &
		sleep 1
		redirect "Copying $nm to /models" hf ;;
	*) redirect "Unknown action" ;;
	esac
fi

# ---------------------------------------------------------- status page --
msg=$(field "$QUERY_STRING" msg)
case $page in
	system) render_system ;;
	hardware) render_hardware ;;
	drives) render_drives ;;
	hf) render_hf ;;
esac
eval "$("$MS" cli state 2>/dev/null)"          # mode active running boot
port=$(conf_get "$LLAMA_CONF" LLAMA_PORT); : "${port:=8080}"
host=${HTTP_HOST%%:*}; : "${host:=$(hostname)}"
healthy=no
/usr/libexec/moraine/llm-ready 2 && healthy=yes
engine=$(conf_engine)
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

gpu_u=0 gpu_t=0
[ -n "$dev" ] && gpu_u=$(( (vu + gu) / 1048576 )) gpu_t=$(( (vt + gt) / 1048576 ))
set -- $(awk '/^MemTotal:/ { t = $2 } /^MemAvailable:/ { a = $2 } END { printf "%d %d", (t - a) / 1024, t / 1024 }' /proc/meminfo)
ram_u=$1 ram_t=$2
set -- $(df -Pm "$MODELS" | awk 'NR == 2 { print $3, $2 }')
dsk_u=$1 dsk_t=$2
tdeg=$(printf %s "$temp" | tr -cd 0-9)
of_gib() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.1f of %.1f GiB", a / 1024, b / 1024 }'; }
ring() {   # percent centre label small
	printf '<div><div class="ring" style="--p:%s">%s</div><span>%s</span><small>%s</small></div>\n' "$1" "$2" "$3" "$4"
}
base=http://$(h "$host"):$port

render_head "Dashboard" "$( [ "$running" = yes ] && [ "$healthy" = yes ] && echo "Up and thinking." || { [ "$running" = yes ] && echo "Waking up." || echo "Resting."; } ) $uptime since the last boot."
[ -n "$msg" ] && printf '<div class="msg">%s</div>\n' "$(h "$msg")"
[ -e /etc/moraine/default-password ] && printf '<div class="msg err">The root password is still the default. <a href="%s?page=system">Change it</a> before your network gets ideas.</div>\n' "$SELF"
cat <<EOF
<main>
<section class="card wide" id="loadcard" hidden><h2>Loading <span id="loadmodel"></span></h2>
<progress id="loadbar" value="0" max="100"></progress>
<p class="hint" id="loadtxt"></p></section>
<section class="card" id="srv" data-live><h2>LLM server</h2>
<div class="state $cls"><i></i><div><b>$(case $cls in ok) echo Running ;; warn) echo Loading ;; *) echo Stopped ;; esac)</b><br><span>$( [ -n "$active" ] && h "$active" || echo "no profile yet") $( [ -n "$active" ] && echo "on $(engine_label "$engine")")</span></div></div>
$( [ -n "$starterr" ] && printf '<p class="warn">Last start failed: %s</p>' "$(h "$starterr")")
$( [ "$mode" = swap ] && printf '<p class="hint">Serving every profile: a request&#39;s <code>model</code> picks one.%s</p>' "$( [ -n "$swaprun" ] && printf ' Loaded now: %s.' "$(h "$swaprun")")")
<div class="url"><code>$base/v1</code><button type="button" data-copy="$base/v1">Copy</button></div>
<p class="hint">OpenAI-compatible$(star "$engine" && echo ', and Anthropic at <code>/v1/messages</code>').</p>
<div class="row">
<form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="$( [ "$running" = yes ] && echo stop || echo start )">
<button$( [ "$running" = yes ] || echo ' class="p"')>$( [ "$running" = yes ] && echo 'Stop and unload' || echo 'Start' )</button></form>
$( if [ "$running" = yes ] && [ "$mode" = swap ]; then echo "<a class=\"btn\" href=\"$base/ui\" target=\"_blank\">llama-swap</a>"
elif [ "$running" = yes ] && ! star "$engine" && ! conf_get "$LLAMA_CONF" LLAMA_ARGS | grep -q -- --no-webui; then echo "<a class=\"btn p\" href=\"$base/\" target=\"_blank\">Open chat</a>"; fi )
</div>
<details><summary>Serving options</summary>
<div class="row"><form class="i" method="post" action="$SELF"><input type="hidden" name="action" value="$( [ "$boot" = yes ] && echo boot-off || echo boot-on )"><button>$( [ "$boot" = yes ] && echo "Starts at boot: turn off" || echo "Does not start at boot: turn on" )</button></form>
$( [ "$swap" = yes ] && printf '<form class="i" method="post" action="%s"><input type="hidden" name="action" value="%s"><button>%s</button></form>' "$SELF" "$( [ "$mode" = swap ] && echo mode-single || echo mode-swap )" "$( [ "$mode" = swap ] && echo 'Serve only the active profile' || echo 'Serve all profiles on demand' )" )</div>
<p class="hint">On demand: requests name a profile and llama-swap loads it, one at a time.</p></details>
</section>
<section class="card" id="res" data-live><h2>Resources</h2><div class="rings">
$( [ -n "$dev" ] && ring "$(pct "$gpu_u" "$gpu_t")" "$(pct "$gpu_u" "$gpu_t")%" "GPU memory" "$(of_gib "$gpu_u" "$gpu_t")")
$( [ -n "$tdeg" ] && ring "$tdeg" "$tdeg&deg;" "GPU" "${cus:-?} CUs$( [ "$cumode" = 3 ] && echo ', unlocked')")
$(ring "$(pct "$ram_u" "$ram_t")" "$(pct "$ram_u" "$ram_t")%" "System RAM" "$(of_gib "$ram_u" "$ram_t")")
$(ring "$(pct "$dsk_u" "$dsk_t")" "$(pct "$dsk_u" "$dsk_t")%" "Models" "$(hmib $((dsk_t - dsk_u))) free")
</div>
$( [ -n "$dev" ] || echo '<p class="warn">BC-250 GPU not found. That is the part this whole thing is about.</p>')
<p class="hint">Load $loadavg</p></section>

<section class="card wide" id="profs" data-live><h2>Profiles</h2>
EOF
"$MS" cli list > "$TMP/plist" 2>/dev/null
if [ -s "$TMP/plist" ]; then
	echo '<div class="profs">'
	while IFS='|' read -r p model ctx kv act eng; do
		printf '<div class="prof%s"><b>%s%s</b><span>%s</span><span class="hint">%s, %s</span><div class="row">' \
			"$( [ "$act" = 1 ] && echo ' on')" "$( [ "$act" = 1 ] && echo '<span class="tag ok">active</span>')" "$(h "$p")" "$(h "$model")" "$(engine_label "$eng")" \
			"$( [ "$ctx" = auto ] && echo 'automatic context' || echo "$ctx tokens")"
		printf '<form class="i" method="post" action="%s"><input type="hidden" name="action" value="activate"><input type="hidden" name="profile" value="%s"><button%s>%s</button></form>' \
			"$SELF" "$(h "$p")" "$( [ "$act" = 1 ] || echo ' class="p"' )" "$( [ "$act" = 1 ] && echo Reload || echo Run )"
		printf '<a class="btn" href="%s?page=profile&amp;name=%s">Edit</a>' "$SELF" "$(h "$p")"
		printf '<form class="i" method="post" action="%s" onsubmit="return confirm(%s)"><input type="hidden" name="action" value="delete"><input type="hidden" name="profile" value="%s"><button class="quiet">Delete</button></form></div></div>\n' \
			"$SELF" "'Delete profile $(h "$p")? The model file is kept.'" "$(h "$p")"
	done < "$TMP/plist"
	echo "</div><div class=\"row\"><a class=\"btn p\" href=\"$SELF?page=profile\">New profile</a></div>"
else
	cat <<EOF
<div class="empty"><b>Nobody home yet</b>A profile is a model with its settings. Make one and the board has something to say.
<div class="row"><a class="btn p" href="$SELF?page=profile">New profile</a><a class="btn" href="$SELF?page=hf">Get a model</a></div></div>
EOF
fi
cat <<EOF
</section>

<section class="card wide"><details style="margin:0;border:0;padding:0"$( [ -n "$starterr" ] && echo ' open')><summary>Server log</summary><pre id="log" data-live>$(tail -n 60 "$LOG" 2>/dev/null | esc)</pre></details></section>
</main></body></html>
EOF
