shader_type spatial;
render_mode cull_disabled;

#include "mist.gdshaderinc"

uniform vec3 tint : source_color;

void vertex() {
	float loose = UV.x;
	VERTEX.z += loose * 0.35 * sin(TIME * 4.0 - UV.x * 7.0);
	VERTEX.y += loose * 0.10 * sin(TIME * 3.0 - UV.x * 5.0);
}

void fragment() {
	vec2 edge = min(UV, 1.0 - UV) * vec2(1.5, 1.0);
	float border = step(min(edge.x, edge.y), 0.07);
	ALBEDO = mix(tint, vec3(0.85, 0.62, 0.22), border);
	EMISSION = ALBEDO * 0.25;
	ROUGHNESS = 0.9;
	MIST;
}
