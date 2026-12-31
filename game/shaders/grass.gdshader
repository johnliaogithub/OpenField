shader_type spatial;
render_mode cull_disabled;

#include "mist.gdshaderinc"

uniform vec3 tint : source_color;
uniform float sway;
varying float up;
varying float shade;

void vertex() {
	up = VERTEX.y;
	vec3 root = MODEL_MATRIX[3].xyz;
	shade = 0.8 + 0.4 * fract(sin(dot(root.xz, vec2(12.99, 78.23))) * 43758.5);
	VERTEX.x += up * up * sway * sin(TIME * 1.7 + root.x * 0.13 + root.z * 0.1);
	NORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	ALBEDO = tint * shade * (0.55 + 0.6 * up);
	NORMAL = normalize((VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
	MIST;
}
