shader_type spatial;
// One horse, posed from horse.res like the soldiers, with a coat of any colour.
render_mode cull_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"

uniform sampler2D poses : filter_nearest, repeat_disable;
uniform sampler2D skin : source_color, filter_linear_mipmap;
uniform vec3 clip;  // first row, length, frame
uniform vec3 last_clip;  // the one it's changing from
uniform float changed;  // 0 to 1
uniform vec3 coat : source_color;
uniform vec3 points : source_color;  // mane, tail and legs
uniform float dapple;  // spots of paler hair
uniform bool socks;  // white feet
uniform vec3 cloth : source_color;  // under the saddle
varying float stuff;
varying vec3 rest;

const int LEATHER = 1, COAT = 5, HEAD = 6;

mat4 row_of(int frame, int bone) {
	return transpose(mat4(
		texelFetch(poses, ivec2(bone * 3, frame), 0),
		texelFetch(poses, ivec2(bone * 3 + 1, frame), 0),
		texelFetch(poses, ivec2(bone * 3 + 2, frame), 0),
		vec4(0.0, 0.0, 0.0, 1.0)));
}

mat4 pose(vec3 which, int bone) {
	int first = int(which.z);
	int second = (first + 1) % int(which.y + 0.5);
	int start = int(which.x + 0.5);
	float share = fract(which.z);
	return row_of(start + first, bone) * (1.0 - share) + row_of(start + second, bone) * share;
}

void vertex() {
	int a = int(CUSTOM0.x + 0.5), b = int(CUSTOM0.z + 0.5);
	mat4 bones = pose(clip, a) * CUSTOM0.y + pose(clip, b) * CUSTOM0.w;
	if (changed < 1.0) {
		bones = bones * changed + (pose(last_clip, a) * CUSTOM0.y + pose(last_clip, b) * CUSTOM0.w) * (1.0 - changed);
	}
	rest = VERTEX;
	stuff = CUSTOM1.y * 16.0;
	VERTEX = (MODELVIEW_MATRIX * (bones * vec4(VERTEX, 1.0))).xyz;
	NORMAL = normalize(mat3(MODELVIEW_MATRIX) * mat3(bones) * NORMAL);
}

float hash(vec3 p) {
	return fract(sin(dot(p, vec3(12.99, 78.23, 37.72))) * 43758.5);
}

float noise(vec3 p) {
	vec3 i = floor(p), f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
		mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y),
		f.z);
}

float band(float at, float middle, float half_width) {
	return 1.0 - smoothstep(half_width * 0.8, half_width, abs(at - middle));
}

void fragment() {
	int part = int(stuff + 0.5);
	vec3 own = texture(skin, UV).rgb;
	vec3 color = own;
	float shine = 0.15;
	const vec3 HIDE = vec3(0.075, 0.040, 0.020);
	if (part == LEATHER) {
		color = HIDE * (0.7 + 0.6 * noise(rest * 40.0));
		shine = 0.35;
	} else if (part == COAT || part == HEAD) {
		// The picture is a bay: brown, with black points and white socks.
		float light = dot(own, vec3(0.3, 0.6, 0.1));
		float brown = smoothstep(0.012, 0.05, own.r - own.b);
		float white = smoothstep(0.25, 0.5, own.b);
		float spots = dapple * smoothstep(0.45, 0.75, noise(rest * 11.0)) * brown;
		color = mix(points * (0.4 + 5.0 * light), coat * (0.35 + 2.4 * light), brown);
		color = mix(color, vec3(0.42, 0.41, 0.39), spots * 0.35);
		color = mix(color, socks ? own * 0.7 : points, white);
		shine = 0.25;
		if (part == COAT) {
			// A saddle cloth with a border, and the girth that holds it on.
			vec2 at = vec2(rest.z + 0.03, rest.y);
			float inside = min(0.33 - abs(at.x), at.y - 0.98);
			float girth = band(rest.z, 0.12, 0.035) * step(at.y, 0.99);
			color = mix(color, HIDE, girth);
			if (inside > 0.0) {
				color = inside < 0.035 ? vec3(0.42, 0.27, 0.07) : cloth * (0.7 + 0.5 * noise(rest * 60.0));
				shine = 0.05;
			}
		} else {
			// Down his face from the poll to the nose, 0 to 1.
			float down = dot(rest - vec3(0.0, 1.866, 0.915), vec3(0.0, -0.73, 0.68)) / 0.53;
			float behind = dot(rest - vec3(0.0, 1.866, 0.915), vec3(0.0, 0.68, 0.73));
			float strap = band(down, 0.72, 0.03) + band(down, 0.20, 0.022);
			strap += band(behind, -0.02, 0.012) * step(0.18, down) * step(down, 0.72);
			color = mix(color, HIDE, min(strap, 1.0));
		}
		float grime = noise(rest * 9.0);
		color = mix(color, vec3(0.085, 0.060, 0.036), smoothstep(0.8, 0.0, rest.y) * (0.35 + 0.5 * grime));
	}
	if (!FRONT_FACING) NORMAL = -NORMAL;
	ALBEDO = color;
	ROUGHNESS = 0.75 - shine * 0.6;
	SPECULAR = shine;
	MIST;
}
