shader_type spatial;

#include "mist.gdshaderinc"

varying vec3 world;

void vertex() {
	world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 p = world.xz;
	float flow = sin(p.x * 0.9 + sin(p.y * 0.21 + TIME) * 2.0) * sin(p.y * 0.55 + TIME * 1.6 + p.x * 0.2);
	float glint = smoothstep(0.82, 0.98, flow);
	ALBEDO = mix(vec3(0.06, 0.19, 0.24), vec3(0.42, 0.58, 0.62), glint * 0.6);
	NORMAL = normalize(NORMAL + (VIEW_MATRIX * vec4(flow * 0.05, 0.0, flow * 0.07, 0.0)).xyz);
	ROUGHNESS = 0.12;
	SPECULAR = 0.6;
	MIST;
}
