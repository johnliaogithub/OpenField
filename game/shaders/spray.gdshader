shader_type spatial;
// One burst of blood per instance, thrown along its -Z. Each drop is a quad:
// UV its corner, UV2 and COLOR its luck. INSTANCE_CUSTOM: start, force.
render_mode cull_disabled, shadows_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"

uniform float now;
const float LIFE = 0.75;
varying float mist;
varying vec2 corner;
varying float fade;

void vertex() {
	float age = now - INSTANCE_CUSTOM.x;
	float force = INSTANCE_CUSTOM.y;
	corner = UV * 2.0 - 1.0;
	mist = step(0.8, COLOR.b);
	fade = 1.0 - age / LIFE;
	if (age < 0.0 || age > LIFE || (COLOR.b < 0.6 && COLOR.b > force * 0.6)) {
		VERTEX = vec3(0.0, 0.0, 1e6);
	} else {
		vec3 push = vec3((UV2.x - 0.5) * 2.2, 0.4 + UV2.y * 2.6, -0.6 - COLOR.r * 3.2) * (0.6 + 0.6 * force);
		if (mist > 0.5) push *= 0.3;
		vec3 at = push * age + vec3(0.0, -4.9 * age * age * (1.0 - 0.8 * mist), 0.0);
		vec3 speed = push + vec3(0.0, -9.8 * age, 0.0);
		vec3 middle = (MODELVIEW_MATRIX * vec4(at, 1.0)).xyz;
		vec2 along = normalize((mat3(MODELVIEW_MATRIX) * speed).xy + vec2(0.0001));
		vec2 size = mist > 0.5 ? vec2(0.10 + 0.5 * age) : vec2(0.007 + 0.015 * COLOR.g * COLOR.g) * vec2(3.2, 1.0);
		VERTEX = middle + vec3(along * corner.x * size.x + vec2(-along.y, along.x) * corner.y * size.y, 0.0);
	}
	NORMAL = vec3(0.0, 0.0, 1.0);
}

void fragment() {
	float round = 1.0 - smoothstep(0.55, 1.0, length(corner));
	ALBEDO = vec3(0.33, 0.010, 0.008);
	ALPHA = mist > 0.5 ? round * 0.32 * fade : round;
	ROUGHNESS = 0.4;
	MIST;
}
