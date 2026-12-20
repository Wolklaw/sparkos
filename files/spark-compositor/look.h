/* The compositor's look: the reader for appearance.json (theme, glitch, high_contrast) and the
 * palette it picks. Plain C with no wlroots, so tests/look-probe.c builds it on its own and
 * tests/test_look.py holds it to files/spark-common/a11y.py.
 *
 * Same rules as a11y.py: the system default (SPARK_APPEARANCE_SYSTEM, else
 * /etc/spark/appearance.json) is read first, then the user's file ($XDG_CONFIG_HOME, else
 * ~/.config, then spark/appearance.json) wins key by key. A missing file adds nothing. A key
 * that is missing, or not of the right type ("theme" other than "dark"/"light", "glitch" or
 * "high_contrast" not true/false), keeps the value under it. Defaults: dark, glitch on, high
 * contrast off. A file that is there but is not valid JSON (a writer half-way) is reported, so
 * the compositor can keep the last good look. */
#ifndef SPARK_LOOK_H
#define SPARK_LOOK_H

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "palette.h"

struct look_cfg {
	bool light, hc, glitch;
};

static const struct look_cfg LOOK_DEFAULT = { .light = false, .hc = false, .glitch = true };

/* ---- a strict JSON scanner, just enough to walk one object and skip any value ---- */

static const char *look_json_ws(const char *p) {
	while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
	return p;
}

/* a JSON string at p into out (cap bytes, may be NULL to skip it); NULL when it is not one.
 * \u escapes become '?', so they never match a key or value this reader looks for. */
static const char *look_json_str(const char *p, char *out, size_t cap, bool *truncated) {
	if (*p != '"') return NULL;
	p++;
	size_t n = 0;
	if (truncated) *truncated = false;
	while (*p && *p != '"') {
		unsigned char c = (unsigned char)*p;
		if (c < 0x20) return NULL;
		char ch;
		if (c == '\\') {
			p++;
			switch (*p) {
			case '"': case '\\': case '/': ch = *p; break;
			case 'b': ch = '\b'; break;
			case 'f': ch = '\f'; break;
			case 'n': ch = '\n'; break;
			case 'r': ch = '\r'; break;
			case 't': ch = '\t'; break;
			case 'u':
				for (int i = 1; i <= 4; i++)
					if (!isxdigit((unsigned char)p[i])) return NULL;
				p += 4;
				ch = '?';
				break;
			default: return NULL;
			}
			p++;
		} else {
			ch = (char)c;
			p++;
		}
		if (out && cap > 0) {
			if (n + 1 < cap) out[n++] = ch;
			else if (truncated) *truncated = true;
		}
	}
	if (*p != '"') return NULL;
	if (out && cap > 0) out[n] = '\0';
	return p + 1;
}

/* the end of the JSON value at p, or NULL when it is not valid */
static const char *look_json_skip(const char *p, int depth) {
	if (depth > 32) return NULL;
	p = look_json_ws(p);
	if (*p == '"') return look_json_str(p, NULL, 0, NULL);
	if (*p == '{' || *p == '[') {
		bool obj = *p == '{';
		char close = obj ? '}' : ']';
		p = look_json_ws(p + 1);
		if (*p == close) return p + 1;
		for (;;) {
			if (obj) {
				p = look_json_str(p, NULL, 0, NULL);
				if (!p) return NULL;
				p = look_json_ws(p);
				if (*p != ':') return NULL;
				p++;
			}
			p = look_json_skip(p, depth + 1);
			if (!p) return NULL;
			p = look_json_ws(p);
			if (*p == close) return p + 1;
			if (*p != ',') return NULL;
			p = look_json_ws(p + 1);
		}
	}
	if (!strncmp(p, "true", 4)) return p + 4;
	if (!strncmp(p, "false", 5)) return p + 5;
	if (!strncmp(p, "null", 4)) return p + 4;
	if (*p == '-' || (*p >= '0' && *p <= '9')) {
		if (*p == '-') p++;
		if (*p == '0') p++;
		else if (*p >= '1' && *p <= '9') { while (*p >= '0' && *p <= '9') p++; }
		else return NULL;
		if (*p == '.') {
			p++;
			if (*p < '0' || *p > '9') return NULL;
			while (*p >= '0' && *p <= '9') p++;
		}
		if (*p == 'e' || *p == 'E') {
			p++;
			if (*p == '+' || *p == '-') p++;
			if (*p < '0' || *p > '9') return NULL;
			while (*p >= '0' && *p <= '9') p++;
		}
		return p;
	}
	return NULL;
}

/* true/false at p as a whole JSON literal: 1 true, 0 false, -1 neither */
static int look_json_bool(const char *p) {
	if (!strncmp(p, "true", 4)) return 1;
	if (!strncmp(p, "false", 5)) return 0;
	return -1;
}

/* Overlay the keys of the JSON document in buf on *cfg. false when buf is not valid JSON
 * (then *cfg is left as it was). Valid JSON that is not an object adds nothing, as in a11y.py.
 * A key given twice: the last one wins, as in Python's json. */
static bool look_parse(const char *buf, struct look_cfg *cfg) {
	struct look_cfg tmp = *cfg;
	const char *p = look_json_ws(buf);
	if (*p != '{') {
		p = look_json_skip(p, 0);
		return p && *look_json_ws(p) == '\0';
	}
	p = look_json_ws(p + 1);
	if (*p == '}') {
		p++;
	} else {
		for (;;) {
			char key[32];
			bool ktrunc = false;
			p = look_json_str(p, key, sizeof key, &ktrunc);
			if (!p) return false;
			p = look_json_ws(p);
			if (*p != ':') return false;
			p = look_json_ws(p + 1);
			const char *end = look_json_skip(p, 1);
			if (!end) return false;
			if (!ktrunc && !strcmp(key, "theme") && *p == '"') {
				char val[16];
				bool vtrunc = false;
				if (look_json_str(p, val, sizeof val, &vtrunc) && !vtrunc) {
					if (!strcmp(val, "light")) tmp.light = true;
					else if (!strcmp(val, "dark")) tmp.light = false;
				}
			} else if (!ktrunc && !strcmp(key, "glitch")) {
				int b = look_json_bool(p);
				if (b >= 0) tmp.glitch = b;
			} else if (!ktrunc && !strcmp(key, "high_contrast")) {
				int b = look_json_bool(p);
				if (b >= 0) tmp.hc = b;
			}
			p = look_json_ws(end);
			if (*p == '}') { p++; break; }
			if (*p != ',') return false;
			p = look_json_ws(p + 1);
		}
	}
	if (*look_json_ws(p) != '\0') return false;
	*cfg = tmp;
	return true;
}

enum look_read { LOOK_OK, LOOK_MISSING, LOOK_BAD };

/* overlay one file on *cfg */
static enum look_read look_read_file(const char *path, struct look_cfg *cfg) {
	if (!path || !*path) return LOOK_MISSING;
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0) return errno == ENOENT ? LOOK_MISSING : LOOK_BAD;   /* ENOTDIR is bad, as in a11y.py */
	static char buf[65536];
	size_t total = 0;
	for (;;) {
		ssize_t n = read(fd, buf + total, sizeof buf - 1 - total);
		if (n < 0) {
			if (errno == EINTR) continue;
			close(fd);
			return LOOK_BAD;
		}
		if (n == 0) break;
		total += (size_t)n;
		if (total == sizeof buf - 1) {
			char extra;
			bool more = read(fd, &extra, 1) > 0;
			close(fd);
			if (more) return LOOK_BAD;   /* no settings file is 64 KiB */
			fd = -1;
			break;
		}
	}
	if (fd >= 0) close(fd);
	if (total == 0 || memchr(buf, '\0', total)) return LOOK_BAD;
	buf[total] = '\0';
	return look_parse(buf, cfg) ? LOOK_OK : LOOK_BAD;
}

/* the system default and the user's file; "" when there is none (no HOME, too long) */
static void look_paths(char *sys_out, size_t sys_cap, char *user_out, size_t user_cap) {
	const char *sys = getenv("SPARK_APPEARANCE_SYSTEM");
	if (!sys || !*sys) sys = "/etc/spark/appearance.json";
	if (snprintf(sys_out, sys_cap, "%s", sys) >= (int)sys_cap) sys_out[0] = '\0';
	user_out[0] = '\0';
	const char *xdg = getenv("XDG_CONFIG_HOME");
	const char *home = getenv("HOME");
	int n = -1;
	if (xdg && *xdg) n = snprintf(user_out, user_cap, "%s/spark/appearance.json", xdg);
	else if (home && *home) n = snprintf(user_out, user_cap, "%s/.config/spark/appearance.json", home);
	if (n < 0 || n >= (int)user_cap) user_out[0] = '\0';
}

/* Both files over the defaults into *cfg. false when a file that is there could not be read
 * or parsed: *cfg then holds what a11y.load() gives (that file skipped), and a running
 * compositor keeps its last good look instead (a11y.load_strict). */
static bool look_read_all(struct look_cfg *cfg) {
	char sys_path[512], user_path[512];
	look_paths(sys_path, sizeof sys_path, user_path, sizeof user_path);
	*cfg = LOOK_DEFAULT;
	bool sys_ok = look_read_file(sys_path, cfg) != LOOK_BAD;
	bool user_ok = look_read_file(user_path, cfg) != LOOK_BAD;
	return sys_ok && user_ok;
}

/* palettes.pick(): high contrast picks the HC palette; glitch off or high contrast on means no
 * channel slip (slip false, the channel colours zero, never drawn) */
static void look_pick(const struct look_cfg *cfg, struct spark_palette *out) {
	*out = cfg->hc ? (cfg->light ? SPARK_LIGHT_HC : SPARK_DARK_HC)
	               : (cfg->light ? SPARK_LIGHT : SPARK_DARK);
	if (cfg->hc || !cfg->glitch) {
		out->slip = false;
		out->ch_a = 0;
		out->ch_b = 0;
	}
}

#endif /* SPARK_LOOK_H */
