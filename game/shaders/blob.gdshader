shader_type spatial;
// The dark patch under a horse.
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_never;

#include "mist.gdshaderinc"

void fragment() {
	ALBEDO = vec3(0.012, 0.010, 0.008);
	ALPHA = 0.6 * (1.0 - smoothstep(0.3, 1.0, length(UV * 2.0 - 1.0))) * (1.0 - MIST_HERE);
}
