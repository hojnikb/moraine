/*
 * moraine-prune-vocab: shrink the vocabulary of a byte-level BPE GGUF
 * model (Qwen3.x, Inkling 2 Mini, Llama 3, ...) to the tokens a chosen
 * set of scripts can produce.
 *
 * A C port of bsaleh03/ASCII-Condensed-prune-tools (prune_vocab.py and
 * verify_prune.py) for the BC-250, with no Python, constant memory and a
 * progress file for Moraine's UIs. Same rules:
 *
 *   - the keep-set is defined per character, so it is closed under
 *     substring: every merge that produces a kept token has kept parents
 *     and BPE reachability survives;
 *   - special/control tokens, the 256 byte tokens and partial-UTF-8
 *     fragments are always kept, so any text can still be written
 *     (dropped characters cost one token per UTF-8 byte);
 *   - rows of token_embd.weight / output.weight are gathered in
 *     quantized space: every surviving row and every other tensor is
 *     bit-identical to the source.
 *
 * Additions:
 *   - padded vocabularies (Inkling 2: 200058 tokens, 201024 rows; keys
 *     <arch>.vocab_size / vocab_size_unpadded) keep a padded tail;
 *   - every *_token_id(s) key is remapped and its tokens are kept;
 *   - models with another vocabulary-sized tensor are refused;
 *   - a "latin" policy (ASCII, Latin-1, Latin Extended-A plus the P1G
 *     symbols) for European languages (č š ž ...);
 *   - provenance keys moraine.vocab_prune.* in the output.
 *
 * usage: moraine-prune-vocab [options] SRC.gguf DST.gguf
 *        moraine-prune-vocab --dry-run [options] SRC.gguf
 *   --policy P1|P1M|P1G|P2|latin|english   (english = P1G; default english)
 *   --keep-chars STR   --drop-chars STR
 *   --progress FILE    "done total" in bytes, rewritten while working
 *   --no-verify        skip the check of the written file
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

enum { T_U8, T_I8, T_U16, T_I16, T_U32, T_I32, T_F32, T_BOOL, T_STR, T_ARR, T_U64, T_I64, T_F64 };
static const int tsize[] = { 1, 1, 2, 2, 4, 4, 4, 1, 0, 0, 8, 8, 8 };

static void die(const char *fmt, ...) __attribute__((noreturn, format(printf, 1, 2)));
#include <stdarg.h>
static void die(const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	fputs("moraine-prune-vocab: ", stderr);
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
	exit(1);
}

static void *xmalloc(size_t n)
{
	void *p = malloc(n ? n : 1);
	if (!p) die("out of memory");
	return p;
}

/* ------------------------------------------------------------ GGUF ---- */

typedef struct { const uint8_t *p; size_t len; } str_t;

typedef struct {
	char *key;
	uint32_t type;
	size_t vofs, vlen;     /* value bytes within meta (type tag excluded) */
} kv_t;

typedef struct {
	char *name;
	uint32_t nd;
	uint64_t ne[4];
	uint32_t type;
	uint64_t ofs;          /* relative to data start */
	uint64_t nbytes;
} tinfo_t;

typedef struct {
	int fd;
	uint64_t fsize;
	uint32_t version;
	uint8_t *meta;         /* header + kv + tensor infos */
	size_t meta_len;
	kv_t *kv;
	uint64_t n_kv;
	tinfo_t *t;
	uint64_t n_t;
	uint32_t align;
	uint64_t data_start;
} gguf_t;

static size_t pos;
static const uint8_t *buf;
static size_t buflen;

static void need(size_t n)
{
	if (pos + n > buflen) die("truncated GGUF header");
}
static uint32_t r32(void) { uint32_t v; need(4); memcpy(&v, buf + pos, 4); pos += 4; return v; }
static uint64_t r64(void) { uint64_t v; need(8); memcpy(&v, buf + pos, 8); pos += 8; return v; }
static str_t rstr(void)
{
	str_t s;
	uint64_t n = r64();
	need(n);
	s.p = buf + pos;
	s.len = n;
	pos += n;
	return s;
}

static void skip_value(uint32_t t)
{
	if (t == T_STR) { rstr(); return; }
	if (t == T_ARR) {
		uint32_t et = r32();
		uint64_t n = r64();
		if (et == T_STR) { for (uint64_t i = 0; i < n; i++) rstr(); return; }
		if (et >= sizeof(tsize) / sizeof(tsize[0]) || !tsize[et]) die("unsupported array type %u", et);
		need(n * tsize[et]);
		pos += n * tsize[et];
		return;
	}
	if (t >= sizeof(tsize) / sizeof(tsize[0]) || !tsize[t]) die("unknown value type %u", t);
	need(tsize[t]);
	pos += tsize[t];
}

static int read_all(int fd, void *b, size_t n, uint64_t off)
{
	size_t done = 0;
	while (done < n) {
		ssize_t r = pread(fd, (char *)b + done, n - done, (off_t)(off + done));
		if (r < 0) { if (errno == EINTR) continue; return -1; }
		if (r == 0) return -1;
		done += r;
	}
	return 0;
}

/* Known ggml block sizes (elements, bytes) for an exact tensor size. Types
 * not listed fall back to the distance to the next tensor. */
static int type_block(uint32_t t, uint32_t *be, uint32_t *bb)
{
	static const struct { uint32_t t, e, b; } tab[] = {
		{0, 1, 4}, {1, 1, 2}, {2, 32, 18}, {3, 32, 20}, {6, 32, 22}, {7, 32, 24},
		{8, 32, 34}, {9, 32, 36}, {10, 256, 84}, {11, 256, 110}, {12, 256, 144},
		{13, 256, 176}, {14, 256, 210}, {15, 256, 292}, {16, 256, 66}, {17, 256, 74},
		{18, 256, 98}, {19, 256, 50}, {20, 32, 18}, {21, 256, 110}, {22, 256, 82},
		{23, 256, 136}, {24, 1, 1}, {25, 1, 2}, {26, 1, 4}, {27, 1, 8}, {28, 1, 8},
		{29, 256, 56}, {30, 1, 2}, {34, 256, 54}, {35, 256, 66}, {39, 32, 17},
	};
	for (size_t i = 0; i < sizeof(tab) / sizeof(tab[0]); i++)
		if (tab[i].t == t) { *be = tab[i].e; *bb = tab[i].b; return 1; }
	return 0;
}

static int cmp_ofs(const void *a, const void *b)
{
	const tinfo_t *x = *(tinfo_t * const *)a, *y = *(tinfo_t * const *)b;
	return x->ofs < y->ofs ? -1 : x->ofs > y->ofs;
}

static void gguf_open(gguf_t *g, const char *path)
{
	struct stat st;
	memset(g, 0, sizeof(*g));
	g->fd = open(path, O_RDONLY);
	if (g->fd < 0) die("%s: %s", path, strerror(errno));
	if (fstat(g->fd, &st)) die("%s: %s", path, strerror(errno));
	g->fsize = st.st_size;

	/* Metadata is at most a few tens of MiB (vocab + merges): grow until
	 * the header parses. */
	size_t cap = 8u << 20;
	for (;;) {
		if (cap > g->fsize) cap = g->fsize;
		free(g->meta);
		g->meta = xmalloc(cap);
		if (read_all(g->fd, g->meta, cap, 0)) die("%s: read error", path);
		buf = g->meta; buflen = cap; pos = 0;
		/* parse; a truncation longjmp-free retry: check size first */
		if (cap < 24) die("%s: not a GGUF file", path);
		if (memcmp(buf, "GGUF", 4)) die("%s: not a GGUF file", path);
		pos = 4;
		g->version = r32();
		if (g->version < 2) die("GGUF v1 is not supported");
		g->n_t = r64(); g->n_kv = r64();
		/* dry-parse to find the end; enlarge on truncation */
		size_t save = pos; int ok = 1;
		{
			/* manual bounded scan */
			for (uint64_t i = 0; i < g->n_kv && ok; i++) {
				if (pos + 8 > buflen) { ok = 0; break; }
				uint64_t kl; memcpy(&kl, buf + pos, 8);
				if (pos + 8 + kl + 4 > buflen) { ok = 0; break; }
				pos += 8 + kl;
				uint32_t t; memcpy(&t, buf + pos, 4); pos += 4;
				/* bounded skip */
				size_t before = pos;
				if (t == T_STR) {
					if (pos + 8 > buflen) { ok = 0; break; }
					uint64_t n; memcpy(&n, buf + pos, 8);
					if (pos + 8 + n > buflen) { ok = 0; break; }
					pos += 8 + n;
				} else if (t == T_ARR) {
					if (pos + 12 > buflen) { ok = 0; break; }
					uint32_t et; uint64_t n;
					memcpy(&et, buf + pos, 4); memcpy(&n, buf + pos + 4, 8); pos += 12;
					if (et == T_STR) {
						for (uint64_t j = 0; j < n; j++) {
							if (pos + 8 > buflen) { ok = 0; break; }
							uint64_t l; memcpy(&l, buf + pos, 8);
							if (pos + 8 + l > buflen) { ok = 0; break; }
							pos += 8 + l;
						}
					} else {
						if (et >= sizeof(tsize) / sizeof(tsize[0]) || !tsize[et]) die("unsupported array type %u", et);
						if (pos + n * tsize[et] > buflen) { ok = 0; break; }
						pos += n * tsize[et];
					}
				} else {
					if (t >= sizeof(tsize) / sizeof(tsize[0]) || !tsize[t]) die("unknown value type %u", t);
					if (pos + tsize[t] > buflen) { ok = 0; break; }
					pos += tsize[t];
				}
				(void)before;
			}
			for (uint64_t i = 0; i < g->n_t && ok; i++) {
				if (pos + 8 > buflen) { ok = 0; break; }
				uint64_t l; memcpy(&l, buf + pos, 8);
				if (pos + 8 + l + 4 > buflen) { ok = 0; break; }
				pos += 8 + l;
				uint32_t nd; memcpy(&nd, buf + pos, 4); pos += 4;
				if (nd > 4) die("tensor with %u dimensions", nd);
				if (pos + 8 * nd + 12 > buflen) { ok = 0; break; }
				pos += 8 * nd + 12;
			}
		}
		if (ok) { pos = save; break; }
		if (cap == g->fsize) die("%s: truncated GGUF header", path);
		cap *= 2;
	}

	g->kv = xmalloc(sizeof(kv_t) * g->n_kv);
	g->align = 32;
	for (uint64_t i = 0; i < g->n_kv; i++) {
		str_t k = rstr();
		kv_t *e = &g->kv[i];
		e->key = xmalloc(k.len + 1);
		memcpy(e->key, k.p, k.len); e->key[k.len] = 0;
		e->type = r32();
		e->vofs = pos;
		skip_value(e->type);
		e->vlen = pos - e->vofs;
		if (!strcmp(e->key, "general.alignment") && e->type == T_U32) {
			memcpy(&g->align, buf + e->vofs, 4);
			if (!g->align || (g->align & (g->align - 1))) die("bad general.alignment");
		}
	}
	g->t = xmalloc(sizeof(tinfo_t) * (g->n_t ? g->n_t : 1));
	for (uint64_t i = 0; i < g->n_t; i++) {
		tinfo_t *t = &g->t[i];
		str_t n = rstr();
		t->name = xmalloc(n.len + 1);
		memcpy(t->name, n.p, n.len); t->name[n.len] = 0;
		t->nd = r32();
		for (uint32_t d = 0; d < 4; d++) t->ne[d] = 1;
		for (uint32_t d = 0; d < t->nd; d++) t->ne[d] = r64();
		t->type = r32();
		t->ofs = r64();
	}
	g->meta_len = pos;
	g->data_start = (pos + g->align - 1) / g->align * g->align;

	/* sizes: exact from the type table, else distance to the next tensor */
	tinfo_t **ord = xmalloc(sizeof(*ord) * (g->n_t ? g->n_t : 1));
	for (uint64_t i = 0; i < g->n_t; i++) ord[i] = &g->t[i];
	qsort(ord, g->n_t, sizeof(*ord), cmp_ofs);
	for (uint64_t i = 0; i < g->n_t; i++) {
		tinfo_t *t = ord[i];
		uint64_t end = i + 1 < g->n_t ? ord[i + 1]->ofs : g->fsize - g->data_start;
		uint32_t be, bb;
		if (end < t->ofs) die("overlapping tensors");
		if (type_block(t->type, &be, &bb)) {
			uint64_t n = 1;
			for (uint32_t d = 0; d < 4; d++) n *= t->ne[d];
			if (t->ne[0] % be) die("%s: row length %" PRIu64 " not a multiple of the block size", t->name, t->ne[0]);
			t->nbytes = n / be * bb;
			if (t->nbytes > end - t->ofs) die("%s: tensor runs past the next one (split model?)", t->name);
		} else {
			t->nbytes = end - t->ofs;
		}
	}
	free(ord);
	if (g->data_start > g->fsize) die("truncated file");
}

static kv_t *kv_find(gguf_t *g, const char *key)
{
	for (uint64_t i = 0; i < g->n_kv; i++)
		if (!strcmp(g->kv[i].key, key)) return &g->kv[i];
	return NULL;
}

static tinfo_t *t_find(gguf_t *g, const char *name)
{
	for (uint64_t i = 0; i < g->n_t; i++)
		if (!strcmp(g->t[i].name, name)) return &g->t[i];
	return NULL;
}

static int kv_int(gguf_t *g, kv_t *e, int64_t *out)
{
	const uint8_t *p = g->meta + e->vofs;
	switch (e->type) {
	case T_U8: *out = *p; return 1;
	case T_I8: *out = (int8_t)*p; return 1;
	case T_U16: { uint16_t v; memcpy(&v, p, 2); *out = v; return 1; }
	case T_I16: { int16_t v; memcpy(&v, p, 2); *out = v; return 1; }
	case T_U32: { uint32_t v; memcpy(&v, p, 4); *out = v; return 1; }
	case T_I32: { int32_t v; memcpy(&v, p, 4); *out = v; return 1; }
	case T_U64: { uint64_t v; memcpy(&v, p, 8); *out = (int64_t)v; return 1; }
	case T_I64: { int64_t v; memcpy(&v, p, 8); *out = v; return 1; }
	}
	return 0;
}

static str_t kv_str(gguf_t *g, kv_t *e)
{
	str_t s = { NULL, 0 };
	if (!e || e->type != T_STR) return s;
	buf = g->meta; buflen = g->meta_len; pos = e->vofs;
	return rstr();
}

/* string array -> offsets into meta */
static str_t *kv_strarr(gguf_t *g, kv_t *e, uint64_t *n)
{
	*n = 0;
	if (!e || e->type != T_ARR) return NULL;
	buf = g->meta; buflen = g->meta_len; pos = e->vofs;
	uint32_t et = r32();
	if (et != T_STR) return NULL;
	*n = r64();
	str_t *a = xmalloc(sizeof(str_t) * (*n ? *n : 1));
	for (uint64_t i = 0; i < *n; i++) a[i] = rstr();
	return a;
}

/* int array -> values */
static int64_t *kv_intarr(gguf_t *g, kv_t *e, uint64_t *n, uint32_t *etype)
{
	*n = 0;
	if (!e || e->type != T_ARR) return NULL;
	buf = g->meta; buflen = g->meta_len; pos = e->vofs;
	uint32_t et = r32();
	*etype = et;
	if (et == T_STR || et == T_F32 || et == T_F64 || et == T_BOOL || et >= sizeof(tsize) / sizeof(tsize[0])) return NULL;
	*n = r64();
	int64_t *a = xmalloc(sizeof(int64_t) * (*n ? *n : 1));
	for (uint64_t i = 0; i < *n; i++) {
		const uint8_t *p = buf + pos;
		switch (et) {
		case T_U8: a[i] = *p; break;
		case T_I8: a[i] = (int8_t)*p; break;
		case T_U16: { uint16_t v; memcpy(&v, p, 2); a[i] = v; break; }
		case T_I16: { int16_t v; memcpy(&v, p, 2); a[i] = v; break; }
		case T_U32: { uint32_t v; memcpy(&v, p, 4); a[i] = v; break; }
		case T_I32: { int32_t v; memcpy(&v, p, 4); a[i] = v; break; }
		case T_U64: { uint64_t v; memcpy(&v, p, 8); a[i] = (int64_t)v; break; }
		case T_I64: { int64_t v; memcpy(&v, p, 8); a[i] = v; break; }
		}
		pos += tsize[et];
	}
	return a;
}

/* -------------------------------------------------------- tokenizer ---- */

/* GPT-2 byte-level alphabet: byte -> code point, and back. */
static int u2b[324];
static void init_bytes(void)
{
	int n = 0;
	for (int i = 0; i < 324; i++) u2b[i] = -1;
	for (int b = 0; b < 256; b++) {
		int keep = (b >= 33 && b <= 126) || (b >= 161 && b <= 172) || (b >= 174 && b <= 255);
		int cp = keep ? b : 256 + n++;
		u2b[cp] = b;
	}
}

/* next UTF-8 code point; -1 on invalid (strict: no overlongs/surrogates) */
static int32_t utf8_next(const uint8_t *s, size_t len, size_t *i)
{
	uint8_t c = s[*i];
	size_t n;
	int32_t cp;
	if (c < 0x80) { (*i)++; return c; }
	if ((c & 0xE0) == 0xC0) { n = 1; cp = c & 0x1F; }
	else if ((c & 0xF0) == 0xE0) { n = 2; cp = c & 0x0F; }
	else if ((c & 0xF8) == 0xF0) { n = 3; cp = c & 0x07; }
	else return -1;
	if (*i + n >= len) return -1;
	for (size_t k = 1; k <= n; k++) {
		uint8_t d = s[*i + k];
		if ((d & 0xC0) != 0x80) return -1;
		cp = (cp << 6) | (d & 0x3F);
	}
	if ((n == 1 && cp < 0x80) || (n == 2 && cp < 0x800) || (n == 3 && cp < 0x10000) || cp > 0x10FFFF ||
	    (cp >= 0xD800 && cp <= 0xDFFF))
		return -1;
	*i += n + 1;
	return cp;
}

/* token piece (GPT-2 alphabet) -> raw bytes; returns length or -1 */
static int piece_bytes(str_t p, uint8_t *out, int cap)
{
	size_t i = 0;
	int n = 0;
	while (i < p.len) {
		int32_t cp = utf8_next(p.p, p.len, &i);
		if (cp < 0 || cp >= 324 || u2b[cp] < 0) return -1;
		if (n >= cap) return -1;
		out[n++] = (uint8_t)u2b[cp];
	}
	return n;
}

/* ------------------------------------------------------------ policy ---- */

static const char *P1M_EXTRA =
	"→←↔↓↑↕" "≤≥≠≈∞" "∈∉⊆⊂∪∩" "⌈⌉⌊⌋" "∑∏√±×÷" "²³·…" "–—’“”•";
static const char *P1G_MORE =
	"αβγδεζηθικλμνξπρστυφχψωΑΒΓΔΕΖΗΘΛΞΠΡΣΦΨΩ" "¬∀≫⇒" "─│━║═╗╝" "✓✔" "█░" "°µ′″"
	"€£¥¢" "§©®™" "¹½¼¾" "«»‘";

#define MAXX 512
static int32_t extra[MAXX];
static int n_extra;

static void extra_add(const char *s, int add)
{
	size_t i = 0, len = strlen(s);
	while (i < len) {
		int32_t cp = utf8_next((const uint8_t *)s, len, &i);
		if (cp < 0) die("--keep-chars/--drop-chars: invalid UTF-8");
		if (cp < 128) { if (!add) die("ASCII cannot be dropped: it would break byte fallback"); continue; }
		int found = -1;
		for (int k = 0; k < n_extra; k++) if (extra[k] == cp) found = k;
		if (add && found < 0) { if (n_extra >= MAXX) die("too many extra characters"); extra[n_extra++] = cp; }
		if (!add && found >= 0) extra[found] = extra[--n_extra];
	}
}
static int is_extra(int32_t cp)
{
	for (int k = 0; k < n_extra; k++) if (extra[k] == cp) return 1;
	return 0;
}

static int latin_range;   /* P2 / latin: U+00A0..U+024F */

/* 0 drop, 1 special, 2 byte, 3 partial, 4 ascii, 5 accented, 6 extra */
static int classify(str_t piece, int32_t ttype)
{
	uint8_t raw[1024];
	int n;
	if (ttype != 1) return 1;
	n = piece_bytes(piece, raw, sizeof(raw));
	if (n < 0) return 1;
	if (n == 1) return 2;
	size_t i = 0;
	int ascii = 1, acc = 1, ext = 1;
	while (i < (size_t)n) {
		int32_t cp = utf8_next(raw, n, &i);
		if (cp < 0) return 3;
		if (cp < 128) continue;
		ascii = 0;
		if (!(latin_range && cp >= 0xA0 && cp <= 0x24F)) acc = 0;
		if (!is_extra(cp)) ext = 0;
		if (!acc && !ext) {
			/* keep scanning for invalid UTF-8 (partial fragments win) */
			while (i < (size_t)n) if (utf8_next(raw, n, &i) < 0) return 3;
			return 0;
		}
	}
	if (ascii) return 4;
	/* a mix of accented and extra characters is fine for "latin" */
	if (latin_range) {
		i = 0;
		while (i < (size_t)n) {
			int32_t cp = utf8_next(raw, n, &i);
			if (cp >= 128 && !(cp >= 0xA0 && cp <= 0x24F) && !is_extra(cp)) return 0;
		}
		return acc ? 5 : 6;
	}
	return ext ? 6 : 0;
}

/* ------------------------------------------------------------ hashset ---- */

typedef struct { const uint8_t *p; uint32_t len; } hkey;
static hkey *hs;
static size_t hs_cap;

static uint64_t fnv(const uint8_t *p, size_t n)
{
	uint64_t h = 1469598103934665603ull;
	for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 1099511628211ull; }
	return h;
}
static void hs_init(size_t n)
{
	hs_cap = 16;
	while (hs_cap < n * 2) hs_cap <<= 1;
	hs = calloc(hs_cap, sizeof(hkey));
	if (!hs) die("out of memory");
}
static void hs_add(const uint8_t *p, size_t n)
{
	size_t i = fnv(p, n) & (hs_cap - 1);
	while (hs[i].p) {
		if (hs[i].len == n && !memcmp(hs[i].p, p, n)) return;
		i = (i + 1) & (hs_cap - 1);
	}
	hs[i].p = p; hs[i].len = (uint32_t)n;
}
static int hs_has(const uint8_t *p, size_t n)
{
	size_t i = fnv(p, n) & (hs_cap - 1);
	while (hs[i].p) {
		if (hs[i].len == n && !memcmp(hs[i].p, p, n)) return 1;
		i = (i + 1) & (hs_cap - 1);
	}
	return 0;
}

/* ------------------------------------------------------------ output ---- */

typedef struct { uint8_t *p; size_t len, cap; } wbuf;
static void wb_put(wbuf *w, const void *d, size_t n)
{
	if (w->len + n > w->cap) {
		while (w->len + n > w->cap) w->cap = w->cap ? w->cap * 2 : 1 << 20;
		w->p = realloc(w->p, w->cap);
		if (!w->p) die("out of memory");
	}
	memcpy(w->p + w->len, d, n);
	w->len += n;
}
static void wb_u32(wbuf *w, uint32_t v) { wb_put(w, &v, 4); }
static void wb_u64(wbuf *w, uint64_t v) { wb_put(w, &v, 8); }
static void wb_str(wbuf *w, const void *p, size_t n) { wb_u64(w, n); wb_put(w, p, n); }
static void wb_key(wbuf *w, const char *k, uint32_t t) { wb_str(w, k, strlen(k)); wb_u32(w, t); }

/* progress */
static const char *prog_path;
static uint64_t prog_done, prog_total;
static struct timespec prog_last;
static void progress(int force)
{
	struct timespec now;
	char tmp[4096];
	if (!prog_path) return;
	clock_gettime(CLOCK_MONOTONIC, &now);
	if (!force && (now.tv_sec - prog_last.tv_sec) * 1000 + (now.tv_nsec - prog_last.tv_nsec) / 1000000 < 500) return;
	prog_last = now;
	snprintf(tmp, sizeof(tmp), "%s.tmp", prog_path);
	FILE *f = fopen(tmp, "w");
	if (!f) return;
	fprintf(f, "%" PRIu64 " %" PRIu64 "\n", prog_done, prog_total);
	fclose(f);
	rename(tmp, prog_path);
}

static int out_fd = -1;
static uint64_t out_pos;
static void out_write(const void *p, size_t n)
{
	size_t done = 0;
	while (done < n) {
		ssize_t r = write(out_fd, (const char *)p + done, n - done);
		if (r < 0) { if (errno == EINTR) continue; die("write failed: %s", strerror(errno)); }
		done += r;
	}
	out_pos += n;
}
static void out_pad(uint64_t align)
{
	static const uint8_t z[256];
	uint64_t pad = (align - out_pos % align) % align;
	while (pad) { size_t k = pad > sizeof(z) ? sizeof(z) : pad; out_write(z, k); pad -= k; }
}

/* ------------------------------------------------------------- main ---- */

static int is_vocab_tensor(const char *n) { return !strcmp(n, "token_embd.weight") || !strcmp(n, "output.weight"); }

static int ends_with(const char *s, const char *suf)
{
	size_t a = strlen(s), b = strlen(suf);
	return a >= b && !strcmp(s + a - b, suf);
}

int main(int argc, char **argv)
{
	const char *policy = "english", *keep = "", *drop = "", *src = NULL, *dst = NULL;
	int dry = 0, verify = 1;
	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--policy") && i + 1 < argc) policy = argv[++i];
		else if (!strcmp(argv[i], "--keep-chars") && i + 1 < argc) keep = argv[++i];
		else if (!strcmp(argv[i], "--drop-chars") && i + 1 < argc) drop = argv[++i];
		else if (!strcmp(argv[i], "--progress") && i + 1 < argc) prog_path = argv[++i];
		else if (!strcmp(argv[i], "--dry-run")) dry = 1;
		else if (!strcmp(argv[i], "--no-verify")) verify = 0;
		else if (argv[i][0] == '-' && argv[i][1]) die("unknown option %s", argv[i]);
		else if (!src) src = argv[i];
		else if (!dst) dst = argv[i];
		else die("too many arguments");
	}
	if (!src || (!dry && !dst)) {
		fprintf(stderr, "usage: moraine-prune-vocab [--policy english|latin|P1|P1M|P1G|P2] [--keep-chars S]\n"
		                "         [--drop-chars S] [--progress FILE] [--no-verify] SRC.gguf DST.gguf\n"
		                "       moraine-prune-vocab --dry-run [--policy ...] SRC.gguf\n");
		return 2;
	}
	if (!strcmp(policy, "english")) policy = "P1G";
	if (!strcmp(policy, "P1")) ;
	else if (!strcmp(policy, "P1M")) extra_add(P1M_EXTRA, 1);
	else if (!strcmp(policy, "P1G")) { extra_add(P1M_EXTRA, 1); extra_add(P1G_MORE, 1); }
	else if (!strcmp(policy, "P2")) latin_range = 1;
	else if (!strcmp(policy, "latin")) { latin_range = 1; extra_add(P1M_EXTRA, 1); extra_add(P1G_MORE, 1); }
	else die("unknown policy %s", policy);
	extra_add(keep, 1);
	extra_add(drop, 0);
	init_bytes();

	if (dst) {
		struct stat a, b;
		if (!stat(src, &a) && !stat(dst, &b) && a.st_dev == b.st_dev && a.st_ino == b.st_ino)
			die("source and destination are the same file");
	}
	{
		size_t l = strlen(src);
		if (l > 20 && strstr(src, "-00001-of-")) die("split models (-00001-of-...) are not supported; merge them first");
	}

	gguf_t g;
	gguf_open(&g, src);

	str_t model = kv_str(&g, kv_find(&g, "tokenizer.ggml.model"));
	if (!(model.len == 4 && !memcmp(model.p, "gpt2", 4)) && !(model.len == 3 && !memcmp(model.p, "bpe", 3)))
		die("tokenizer.ggml.model is '%.*s': only byte-level BPE vocabularies (gpt2) can be pruned",
		    (int)model.len, model.p ? (const char *)model.p : "");
	str_t archs = kv_str(&g, kv_find(&g, "general.architecture"));
	char arch[128] = "";
	snprintf(arch, sizeof(arch), "%.*s", (int)archs.len, archs.p ? (const char *)archs.p : "");
	if (kv_find(&g, "moraine.vocab_prune.policy")) die("this file is already pruned");

	uint64_t n_tok, n_tt, n_merge = 0;
	uint32_t tt_type;
	str_t *tok = kv_strarr(&g, kv_find(&g, "tokenizer.ggml.tokens"), &n_tok);
	if (!tok || !n_tok) die("no tokenizer.ggml.tokens");
	int64_t *tt = kv_intarr(&g, kv_find(&g, "tokenizer.ggml.token_type"), &n_tt, &tt_type);
	if (!tt) die("no tokenizer.ggml.token_type: special tokens cannot be identified, so they cannot be protected");
	if (n_tt != n_tok) die("token_type has %" PRIu64 " entries, the vocabulary %" PRIu64, n_tt, n_tok);
	kv_t *mkv = kv_find(&g, "tokenizer.ggml.merges");
	str_t *mer = kv_strarr(&g, mkv, &n_merge);

	tinfo_t *emb = t_find(&g, "token_embd.weight");
	if (!emb || emb->nd < 2) die("no 2-D token_embd.weight");
	uint64_t rows = emb->ne[1];
	if (rows < n_tok) die("token_embd.weight has fewer rows (%" PRIu64 ") than tokens", rows);
	for (uint64_t i = 0; i < g.n_t; i++) {
		tinfo_t *t = &g.t[i];
		if (is_vocab_tensor(t->name)) {
			if (t->nd != 2 || t->ne[1] != rows) die("%s: shape does not match the vocabulary", t->name);
			continue;
		}
		for (uint32_t d = 0; d < t->nd; d++)
			if (t->ne[d] == rows || (t->ne[d] == n_tok && n_tok > 1000))
				die("%s has a vocabulary-sized dimension: not supported (separate MTP/draft embeddings?)", t->name);
	}

	/* keep-set */
	uint8_t *keepf = calloc(n_tok, 1);
	uint64_t st[7] = { 0 };
	for (uint64_t i = 0; i < n_tok; i++) {
		int c = classify(tok[i], (int32_t)tt[i]);
		st[c]++;
		keepf[i] = c != 0;
	}
	/* every token id named in the metadata stays */
	for (uint64_t i = 0; i < g.n_kv; i++) {
		kv_t *e = &g.kv[i];
		if (strncmp(e->key, "tokenizer.ggml.", 15)) continue;
		int64_t v; uint64_t n; uint32_t et;
		if (ends_with(e->key, "_token_id") && kv_int(&g, e, &v)) {
			if (v >= 0 && (uint64_t)v < n_tok && !keepf[v]) { keepf[v] = 1; st[1]++; st[0]--; }
		} else if (ends_with(e->key, "_token_ids")) {
			int64_t *a = kv_intarr(&g, e, &n, &et);
			for (uint64_t k = 0; a && k < n; k++)
				if (a[k] >= 0 && (uint64_t)a[k] < n_tok && !keepf[a[k]]) { keepf[a[k]] = 1; st[1]++; st[0]--; }
			free(a);
		}
	}
	int64_t *old2new = xmalloc(sizeof(int64_t) * n_tok);
	uint64_t n_new = 0;
	for (uint64_t i = 0; i < n_tok; i++) old2new[i] = keepf[i] ? (int64_t)n_new++ : -1;

	/* padded tail (Inkling): keep the padding, rounded to 64 rows */
	uint64_t pad_old = rows - n_tok, new_rows = n_new;
	if (pad_old) new_rows = (n_new + 63) / 64 * 64;
	if (new_rows - n_new > pad_old && pad_old) new_rows = n_new + pad_old;

	/* merges */
	hs_init(n_new + 16);
	for (uint64_t i = 0; i < n_tok; i++) if (keepf[i]) hs_add(tok[i].p, tok[i].len);
	uint8_t *mkeep = calloc(n_merge ? n_merge : 1, 1);
	uint64_t n_mnew = 0;
	uint8_t cat[2048];
	for (uint64_t i = 0; i < n_merge; i++) {
		const uint8_t *sp = memchr(mer[i].p, ' ', mer[i].len);
		if (!sp) continue;
		size_t ll = sp - mer[i].p, rl = mer[i].len - ll - 1;
		if (ll + rl > sizeof(cat)) continue;
		memcpy(cat, mer[i].p, ll); memcpy(cat + ll, sp + 1, rl);
		if (hs_has(mer[i].p, ll) && hs_has(sp + 1, rl) && hs_has(cat, ll + rl)) { mkeep[i] = 1; n_mnew++; }
	}

	/* size report */
	uint64_t old_vb = 0, new_vb = 0;
	for (uint64_t i = 0; i < g.n_t; i++) {
		tinfo_t *t = &g.t[i];
		if (!is_vocab_tensor(t->name)) continue;
		uint64_t rb = t->nbytes / rows;
		if (rb * rows != t->nbytes) die("%s: cannot work out the row size", t->name);
		old_vb += t->nbytes; new_vb += rb * new_rows;
	}
	printf("arch=%s\npolicy=%s\ntokens=%" PRIu64 "\nkept=%" PRIu64 "\ndropped=%" PRIu64 "\n",
	       arch, policy, n_tok, n_new, n_tok - n_new);
	printf("rows=%" PRIu64 "\nnew_rows=%" PRIu64 "\nmerges=%" PRIu64 "\nkept_merges=%" PRIu64 "\n",
	       rows, new_rows, n_merge, n_mnew);
	printf("special=%" PRIu64 "\nbytes=%" PRIu64 "\npartial=%" PRIu64 "\nascii=%" PRIu64 "\naccented=%" PRIu64 "\nextra=%" PRIu64 "\n",
	       st[1], st[2], st[3], st[4], st[5], st[6]);
	printf("vocab_tensor_bytes=%" PRIu64 "\nnew_vocab_tensor_bytes=%" PRIu64 "\nsaved_bytes=%" PRIu64 "\n",
	       old_vb, new_vb, old_vb - new_vb);
	{
		tinfo_t *o = t_find(&g, "output.weight");
		printf("output_saved_bytes=%" PRIu64 "\n", o ? o->nbytes - o->nbytes / rows * new_rows : 0);
	}
	fflush(stdout);
	if (dry) return 0;

	/* ---------------------------------------------- new metadata ---- */
	wbuf w = { 0 };
	wb_put(&w, "GGUF", 4);
	wb_u32(&w, 3);
	wb_u64(&w, g.n_t);
	wb_u64(&w, g.n_kv + 3);
	char vk[160], vku[160];
	snprintf(vk, sizeof(vk), "%s.vocab_size", arch);
	snprintf(vku, sizeof(vku), "%s.vocab_size_unpadded", arch);
	for (uint64_t i = 0; i < g.n_kv; i++) {
		kv_t *e = &g.kv[i];
		const uint8_t *val = g.meta + e->vofs;
		int64_t v;
		if (!strcmp(e->key, "tokenizer.ggml.tokens")) {
			wb_key(&w, e->key, T_ARR); wb_u32(&w, T_STR); wb_u64(&w, n_new);
			for (uint64_t k = 0; k < n_tok; k++) if (keepf[k]) wb_str(&w, tok[k].p, tok[k].len);
		} else if (!strcmp(e->key, "tokenizer.ggml.token_type")) {
			wb_key(&w, e->key, T_ARR); wb_u32(&w, T_I32); wb_u64(&w, n_new);
			for (uint64_t k = 0; k < n_tok; k++) if (keepf[k]) { int32_t x = (int32_t)tt[k]; wb_put(&w, &x, 4); }
		} else if (!strcmp(e->key, "tokenizer.ggml.merges") && mer) {
			wb_key(&w, e->key, T_ARR); wb_u32(&w, T_STR); wb_u64(&w, n_mnew);
			for (uint64_t k = 0; k < n_merge; k++) if (mkeep[k]) wb_str(&w, mer[k].p, mer[k].len);
		} else if (!strcmp(e->key, "tokenizer.ggml.scores") || !strcmp(e->key, "tokenizer.ggml.token_scores")) {
			/* per-token floats: gather like the tokens */
			buf = g.meta; buflen = g.meta_len; pos = e->vofs;
			uint32_t et = r32(); uint64_t n = r64();
			if (n != n_tok || et >= sizeof(tsize) / sizeof(tsize[0]) || !tsize[et]) die("%s: unexpected shape", e->key);
			wb_key(&w, e->key, T_ARR); wb_u32(&w, et); wb_u64(&w, n_new);
			for (uint64_t k = 0; k < n_tok; k++) if (keepf[k]) wb_put(&w, g.meta + pos + k * tsize[et], tsize[et]);
		} else if (!strncmp(e->key, "tokenizer.ggml.", 15) && ends_with(e->key, "_token_id") && kv_int(&g, e, &v)) {
			int64_t nv = (v >= 0 && (uint64_t)v < n_tok) ? old2new[v] : v;
			wb_key(&w, e->key, e->type);
			switch (e->type) {
			case T_U8: case T_I8: { uint8_t x = (uint8_t)nv; wb_put(&w, &x, 1); break; }
			case T_U16: case T_I16: { uint16_t x = (uint16_t)nv; wb_put(&w, &x, 2); break; }
			case T_U32: case T_I32: { uint32_t x = (uint32_t)nv; wb_put(&w, &x, 4); break; }
			default: { uint64_t x = (uint64_t)nv; wb_put(&w, &x, 8); break; }
			}
		} else if (!strncmp(e->key, "tokenizer.ggml.", 15) && ends_with(e->key, "_token_ids")) {
			uint64_t n; uint32_t et;
			int64_t *a = kv_intarr(&g, e, &n, &et);
			if (!a) die("%s: unexpected type", e->key);
			wb_key(&w, e->key, T_ARR); wb_u32(&w, et); wb_u64(&w, n);
			for (uint64_t k = 0; k < n; k++) {
				int64_t nv = (a[k] >= 0 && (uint64_t)a[k] < n_tok) ? old2new[a[k]] : a[k];
				uint8_t x8[8]; memcpy(x8, &nv, 8);
				wb_put(&w, x8, tsize[et]);
			}
			free(a);
		} else if ((!strcmp(e->key, vk) || !strcmp(e->key, vku)) && kv_int(&g, e, &v)) {
			uint64_t nv = !strcmp(e->key, vk) ? new_rows : n_new;
			wb_key(&w, e->key, e->type);
			if (tsize[e->type] == 8) wb_put(&w, &nv, 8);
			else { uint32_t x = (uint32_t)nv; wb_put(&w, &x, 4); }
		} else {
			wb_key(&w, e->key, e->type);
			wb_put(&w, val, e->vlen);
		}
	}
	wb_key(&w, "moraine.vocab_prune.policy", T_STR);
	{
		char pd[256];
		snprintf(pd, sizeof(pd), "%s%s%s", policy, *keep ? " +" : "", keep);
		wb_str(&w, pd, strlen(pd));
	}
	wb_key(&w, "moraine.vocab_prune.source_tokens", T_U32); wb_u32(&w, (uint32_t)n_tok);
	wb_key(&w, "moraine.vocab_prune.kept_tokens", T_U32); wb_u32(&w, (uint32_t)n_new);

	/* tensor infos: same order, data laid out in the source's data order */
	uint64_t *nofs = xmalloc(sizeof(uint64_t) * (g.n_t ? g.n_t : 1));
	uint64_t *nsz = xmalloc(sizeof(uint64_t) * (g.n_t ? g.n_t : 1));
	tinfo_t **ord = xmalloc(sizeof(*ord) * (g.n_t ? g.n_t : 1));
	for (uint64_t i = 0; i < g.n_t; i++) ord[i] = &g.t[i];
	qsort(ord, g.n_t, sizeof(*ord), cmp_ofs);
	uint64_t cur = 0;
	prog_total = 0;
	for (uint64_t k = 0; k < g.n_t; k++) {
		tinfo_t *t = ord[k];
		uint64_t i = t - g.t;
		nsz[i] = is_vocab_tensor(t->name) ? t->nbytes / rows * new_rows : t->nbytes;
		cur = (cur + g.align - 1) / g.align * g.align;
		nofs[i] = cur;
		cur += nsz[i];
		prog_total += nsz[i];
	}
	for (uint64_t i = 0; i < g.n_t; i++) {
		tinfo_t *t = &g.t[i];
		wb_str(&w, t->name, strlen(t->name));
		wb_u32(&w, t->nd);
		for (uint32_t d = 0; d < t->nd; d++) wb_u64(&w, (d == 1 && is_vocab_tensor(t->name)) ? new_rows : t->ne[d]);
		wb_u32(&w, t->type);
		wb_u64(&w, nofs[i]);
	}

	char tmp[4096];
	snprintf(tmp, sizeof(tmp), "%s.part", dst);
	out_fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if (out_fd < 0) die("%s: %s", tmp, strerror(errno));
	out_write(w.p, w.len);
	out_pad(g.align);
	uint64_t data0 = out_pos;
	progress(1);

	size_t cb = 8u << 20;
	uint8_t *cbuf = xmalloc(cb);
	for (uint64_t k = 0; k < g.n_t; k++) {
		tinfo_t *t = ord[k];
		uint64_t i = t - g.t;
		while (out_pos - data0 < nofs[i]) { uint8_t z = 0; out_write(&z, 1); }
		uint64_t base = g.data_start + t->ofs;
		if (is_vocab_tensor(t->name)) {
			uint64_t rb = t->nbytes / rows, n = 0;
			if (rb > cb) die("%s: rows too large", t->name);
			uint64_t per = cb / rb, fill = 0;
			/* kept token rows, then padding rows from the source tail */
			for (uint64_t r = 0; r < rows && n < new_rows; r++) {
				int want = r < n_tok ? keepf[r] : 1;
				if (!want) continue;
				if (read_all(g.fd, cbuf + fill * rb, rb, base + r * rb)) die("read error");
				fill++; n++;
				if (fill == per) { out_write(cbuf, fill * rb); prog_done += fill * rb; fill = 0; progress(0); }
			}
			if (fill) { out_write(cbuf, fill * rb); prog_done += fill * rb; }
			if (n != new_rows) die("%s: wrote %" PRIu64 " rows, expected %" PRIu64, t->name, n, new_rows);
		} else {
			uint64_t left = t->nbytes, off = base;
			while (left) {
				size_t k2 = left > cb ? cb : left;
				if (read_all(g.fd, cbuf, k2, off)) die("read error at %" PRIu64, off);
				out_write(cbuf, k2);
				off += k2; left -= k2; prog_done += k2;
				progress(0);
			}
		}
	}
	if (fsync(out_fd)) die("fsync: %s", strerror(errno));
	close(out_fd);
	progress(1);

	/* ------------------------------------------------- verify ---- */
	if (verify) {
		gguf_t o;
		gguf_open(&o, tmp);
		uint64_t on, ott, om = 0;
		uint32_t et;
		str_t *otok = kv_strarr(&o, kv_find(&o, "tokenizer.ggml.tokens"), &on);
		int64_t *ot = kv_intarr(&o, kv_find(&o, "tokenizer.ggml.token_type"), &ott, &et);
		str_t *omer = kv_strarr(&o, kv_find(&o, "tokenizer.ggml.merges"), &om);
		if (!otok || on != n_new || ott != n_new) die("verify: token count mismatch");
		uint64_t j = 0, nbyte = 0, nspecial = 0;
		for (uint64_t i = 0; i < n_tok; i++) {
			if (tt[i] != 1) nspecial++;
			if (!keepf[i]) continue;
			if (otok[j].len != tok[i].len || memcmp(otok[j].p, tok[i].p, tok[i].len) || ot[j] != tt[i])
				die("verify: token %" PRIu64 " differs", j);
			j++;
		}
		for (uint64_t i = 0; i < on; i++) {
			uint8_t raw[8];
			if (ot[i] == 1 && piece_bytes(otok[i], raw, sizeof(raw)) == 1) nbyte++;
		}
		uint64_t ospecial = 0;
		for (uint64_t i = 0; i < on; i++) if (ot[i] != 1) ospecial++;
		if (ospecial != nspecial) die("verify: special tokens lost (%" PRIu64 " of %" PRIu64 ")", ospecial, nspecial);
		if (nbyte < 256 && st[2] >= 256) die("verify: only %" PRIu64 " of the 256 byte tokens survived", nbyte);
		if (om != n_mnew) die("verify: merge count mismatch");
		/* merges reference kept tokens only */
		hs_init(on + 16);
		for (uint64_t i = 0; i < on; i++) hs_add(otok[i].p, otok[i].len);
		for (uint64_t i = 0; i < om; i++) {
			const uint8_t *sp = memchr(omer[i].p, ' ', omer[i].len);
			if (!sp || !hs_has(omer[i].p, sp - omer[i].p) || !hs_has(sp + 1, omer[i].len - (sp - omer[i].p) - 1))
				die("verify: merge %" PRIu64 " references a dropped token", i);
		}
		/* tensors: vocab rows and samples of every other tensor */
		uint8_t *a = xmalloc(1 << 16), *b = xmalloc(1 << 16);
		for (uint64_t i = 0; i < g.n_t; i++) {
			tinfo_t *s = &g.t[i], *d = t_find(&o, s->name);
			if (!d || d->type != s->type) die("verify: tensor %s missing or changed type", s->name);
			if (is_vocab_tensor(s->name)) {
				uint64_t rb = s->nbytes / rows, nr = 0;
				if (d->ne[1] != new_rows || d->ne[0] != s->ne[0]) die("verify: %s has the wrong shape", s->name);
				if (rb > (1 << 16)) continue;
				for (uint64_t r = 0; r < n_tok; r++) {
					if (!keepf[r]) continue;
					if ((nr & 31) == 0 || nr + 1 == n_new) {   /* every 32nd row and the last */
						if (read_all(g.fd, a, rb, g.data_start + s->ofs + r * rb) ||
						    read_all(o.fd, b, rb, o.data_start + d->ofs + nr * rb) || memcmp(a, b, rb))
							die("verify: %s row %" PRIu64 " differs from source row %" PRIu64, s->name, nr, r);
					}
					nr++;
				}
				continue;
			}
			{
				uint32_t be, bb;
				if (type_block(s->type, &be, &bb) && d->nbytes != s->nbytes) die("verify: %s changed size", s->name);
			}
			for (int k = 0; k < 16; k++) {
				uint64_t n = s->nbytes < 4096 ? s->nbytes : 4096;
				uint64_t at = s->nbytes > n ? (s->nbytes - n) / 15 * k : 0;
				if (read_all(g.fd, a, n, g.data_start + s->ofs + at) ||
				    read_all(o.fd, b, n, o.data_start + d->ofs + at) || memcmp(a, b, n))
					die("verify: %s differs from the source", s->name);
				if (s->nbytes <= n) break;
			}
		}
		printf("verified=yes\n");
	}
	if (rename(tmp, dst)) die("rename %s: %s", dst, strerror(errno));
	printf("written=%s\nsize=%" PRIu64 "\n", dst, out_pos);
	return 0;
}
