shader_type spatial;
// Blood on the ground. INSTANCE_CUSTOM: when it was spilt, seed, how much.
render_mode cull_disabled, shadows_disabled, depth_draw_never;

#include "mist.gdshaderinc"

uniform float now;
varying float seed;
varying float spread;

void vertex() {
	seed = INSTANCE_CUSTOM.y;
	float age = now - INSTANCE_CUSTOM.x;
	// Small splashes land at once; a dying man's pool takes a few seconds.
	spread = age < 0.0 ? 0.0 : mix(1.0, smoothstep(-0.8, 3.5, age), INSTANCE_CUSTOM.z);
}

void fragment() {
	vec2 p = (UV - 0.5) * 2.0;
	float angle = atan(p.y, p.x);
	float edge = 0.66 + 0.11 * sin(angle * 2.0 + seed * 40.0) + 0.07 * sin(angle * 3.0 + seed * 90.0)
		+ 0.04 * sin(angle * 5.0 + seed * 170.0) + 0.02 * sin(angle * 17.0 + seed * 60.0);
	float inside = edge * spread - length(p);
	vec2 cell = floor(p * 9.0);
	float drop = fract(sin(dot(cell + seed * 100.0, vec2(12.99, 78.23))) * 43758.5);
	float spot = step(0.86, drop) * step(length(fract(p * 9.0) - 0.5), 0.45 * (drop - 0.8) * 5.0)
		* step(length(p), 0.95) * step(0.01, spread);
	float wet = max(smoothstep(0.0, 0.08, inside), spot);
	ALBEDO = mix(vec3(0.14, 0.008, 0.005), vec3(0.055, 0.004, 0.003), smoothstep(0.0, 0.5, inside));
	ALPHA = wet * 0.9;
	ROUGHNESS = 0.22;
	SPECULAR = 0.55;
	MIST;
}
