/* Prints what the compositor's reader (look.h) makes of the appearance files named by the
 * environment (SPARK_APPEARANCE_SYSTEM, XDG_CONFIG_HOME, HOME), for tests/test_look.py. */
#include "look.h"

int main(void) {
	struct look_cfg cfg;
	bool ok = look_read_all(&cfg);
	struct spark_palette p;
	look_pick(&cfg, &p);
	printf("strict=%s theme=%s high_contrast=%d glitch=%d slip=%d\n", ok ? "ok" : "bad",
		cfg.light ? "light" : "dark", cfg.hc, cfg.glitch, p.slip);
	printf("bg=%06x panel=%06x panel2=%06x hover=%06x line=%06x line2=%06x text=%06x muted=%06x "
		"dim=%06x accent=%06x on_accent=%06x pink=%06x ch_a=%06x ch_b=%06x\n",
		p.bg, p.panel, p.panel2, p.hover, p.line, p.line2, p.text, p.muted,
		p.dim, p.accent, p.on_accent, p.pink, p.ch_a, p.ch_b);
	return 0;
}
