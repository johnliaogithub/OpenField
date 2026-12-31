shader_type spatial;
// Everything a soldier does between two steps of the battle happens here, so
// ten thousand men cost the processor nothing per frame. Each man's instance
// "transform" isn't one: it holds twelve numbers written by army.gd.
//   row 0: where he was (x, y, z), which way he faced
//   row 1: where he's going,       which way he'll face
//   row 2: his clip's first row in `poses`, its length (negative: play once),
//          the frame he was on at the step, frames per second
// INSTANCE_CUSTOM: luck, blood on him, his kind, and the row of the pose to
// blend from plus one (0: his clip hasn't changed this step). Kind's lowest seven
// bits say which optional parts he wears (SoldierModel.Part), the next two which
// of the four shields his Century carries.
// CUSTOM1: part / 16, stuff / 16, and a place on a round shield. On cloth the
// third is 1 for crests and cloaks, which are always the first colour.
render_mode cull_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"

uniform sampler2D poses : filter_nearest, repeat_disable;
uniform sampler2D skin : source_color, filter_linear;
// Four of each, chosen by luck or by Century.
uniform vec3 cloths[4] : source_color;
uniform vec3 boards[4] : source_color;
uniform vec3 trims[4] : source_color;  // what's painted on the shields
uniform vec3 hairs[4] : source_color;
uniform bool tribal;  // round painted shields, trousers, mail that's in the picture
uniform float share;  // how far between the two steps
uniform float elapsed;  // seconds since the step arrived
uniform vec3 lone_clip;  // for one man with an ordinary transform: row, length, frame
uniform float lone_kind;
varying vec2 look;  // share of dye, shine
varying float kind;
varying vec3 tag;  // stuff, and the place on a round shield
varying float luck;
varying float blood;
varying vec3 rest;

mat4 pose(int frame, int bone) {
	return transpose(mat4(
		texelFetch(poses, ivec2(bone * 3, frame), 0),
		texelFetch(poses, ivec2(bone * 3 + 1, frame), 0),
		texelFetch(poses, ivec2(bone * 3 + 2, frame), 0),
		vec4(0.0, 0.0, 0.0, 1.0)));
}

mat4 mix_poses(mat4 from, mat4 to, float share_of_to) {
	return from * (1.0 - share_of_to) + to * share_of_to;
}

void vertex() {
	mat4 rows = transpose(MODEL_MATRIX);
	vec4 now = mix(rows[0], rows[1], share);
	vec4 clip = rows[2];
	bool lone = lone_clip.y > 0.0;
	if (lone) clip = vec4(lone_clip.xy, 0.0, 0.0);
	float frame = lone ? lone_clip.z : clip.z + elapsed * clip.w;
	float count = abs(clip.y);
	frame = clip.y < 0.0 ? min(frame, count - 1.01) : mod(frame, count);
	int first = int(frame);
	int second = clip.y < 0.0 ? first + 1 : (first + 1) % int(count + 0.5);
	int start = int(clip.x + 0.5);
	float blend = fract(frame);
	int a = int(CUSTOM0.x + 0.5);
	int b = int(CUSTOM0.z + 0.5);
	mat4 bones = pose(start + first, a) * (1.0 - blend) + pose(start + second, a) * blend;
	if (CUSTOM0.w > 0.02) {
		mat4 other = pose(start + first, b) * (1.0 - blend) + pose(start + second, b) * blend;
		bones = bones * CUSTOM0.y + other * CUSTOM0.w;
	}
	const float BLEND_S = 0.15;
	if (!lone && INSTANCE_CUSTOM.w > 0.5 && elapsed < BLEND_S) {
		int before = int(INSTANCE_CUSTOM.w + 0.5) - 1;
		mat4 old = pose(before, a) * CUSTOM0.y + pose(before, b) * CUSTOM0.w;
		bones = mix_poses(old, bones, elapsed / BLEND_S);
	}
	float c = cos(now.w), s = sin(now.w);
	mat3 turn = mat3(vec3(c, 0.0, -s), vec3(0.0, 1.0, 0.0), vec3(s, 0.0, c));
	kind = lone ? lone_kind : INSTANCE_CUSTOM.z;
	float size = 1.0 + (fract(INSTANCE_CUSTOM.x * 41.7) - 0.5) * (tribal ? 0.14 : 0.10);
	if (lone) {
		now = MODEL_MATRIX[3];
		turn = mat3(MODEL_MATRIX);
		size = 1.0;
	}
	vec3 world = now.xyz + turn * (bones * vec4(VERTEX, 1.0)).xyz * size;
	int part = int(CUSTOM1.x * 16.0 + 0.5);
	if (part > 0 && ((int(kind + 0.5) >> (part - 1)) & 1) == 0) world = now.xyz;  // he hasn't got one
	tag = vec3(CUSTOM1.y * 16.0, CUSTOM1.zw);
	rest = VERTEX;
	VERTEX = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	NORMAL = normalize(mat3(VIEW_MATRIX) * turn * mat3(bones) * NORMAL);
	look = UV2;
	luck = lone ? 0.37 : INSTANCE_CUSTOM.x;
	blood = lone ? 0.0 : INSTANCE_CUSTOM.y;
}

const int CLOTH = 1, BOARD = 2, BOARD_BACK = 3, SKIN = 4, HAIR = 5, ARMOUR = 6, METAL = 7, LEGS = 8;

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

void fragment() {
	vec3 own = texture(skin, UV).rgb;
	int stuff = int(tag.x + 0.5);
	// Independent choices from one number.
	int pick_a = int(fract(luck * 7.31) * 4.0);
	int pick_b = int(fract(luck * 23.7) * 4.0);
	float chance = fract(luck * 61.3);
	int century = int(kind + 0.5) >> 7;
	bool back = stuff == BOARD_BACK;
	if (stuff == BOARD && !FRONT_FACING) {  // seen from behind: bare wood
		own = vec3(0.16, 0.09, 0.045);
		back = true;
	} else if (!FRONT_FACING) {  // simplifying turned some triangles over
		NORMAL = -NORMAL;  // undoes Godot's own flip
	}
	vec3 color = own;
	float redness = smoothstep(0.35, 0.7, 1.0 - own.g / max(own.r, 0.001));
	if (stuff == CLOTH) {  // only the dye changes, not the hem's yellow or the mail
		vec3 dye = cloths[tag.y > 0.5 ? 0 : pick_a] * (tribal ? 0.5 + 1.6 * own.r : 0.35 + 2.2 * own.r);
		color = mix(own, dye, look.x * redness);
		if (tribal) color *= mix(0.55, 1.0, redness);  // dull iron rings
	} else if (stuff == BOARD && !back) {
		if (tribal) {
			vec2 at = tag.yz - 0.5;
			float turn = atan(at.y, at.x) + luck * 6.28;
			float pattern = pick_b == 0 ? 0.0 : pick_b == 1 ? step(0.0, sin(turn * 2.0))
				: pick_b == 2 ? step(0.0, sin(turn)) : step(0.35, length(at));
			color = mix(boards[pick_a], trims[pick_b], pattern) * (0.8 + 0.8 * dot(own, vec3(0.33)));
			color = mix(color, own, 0.2 + 0.6 * smoothstep(0.66, 0.74, noise(vec3(at * 9.0, luck * 40.0))));  // worn to the wood
		} else {
			vec3 field = boards[century % 4] * (0.35 + 2.2 * own.r);
			color = mix(trims[century % 4] * (0.3 + 0.9 * own.r), field, redness);
			color *= 0.75 + 0.35 * chance;
		}
	} else if (stuff == SKIN) {
		color *= mix(vec3(0.80, 0.74, 0.70), vec3(1.12, 1.05, 1.02), fract(luck * 13.7));
	} else if (stuff == HAIR) {
		color = hairs[pick_b] * (0.5 + 0.7 * smoothstep(0.0, tribal ? 0.5 : 0.1, dot(own, vec3(0.33))));
	} else if (stuff == LEGS) {
		color *= mix(vec3(1.0), cloths[pick_b] * 9.0, 0.5) * 0.8;
	} else if (stuff == ARMOUR && rest.y > 0.9 && rest.y < 1.42) {
		if (chance < 0.35) {  // a shirt of mail
			vec2 ring = fract(vec2(rest.x + rest.z, rest.y) * 60.0 + vec2(0.0, 0.5 * step(0.5, fract((rest.x + rest.z) * 30.0)))) - 0.5;
			color *= vec3(0.40, 0.39, 0.37) * (0.55 + 1.3 * smoothstep(0.5, 0.2, abs(length(ring) - 0.3) * 4.0));
		} else {  // plates: worn steel in overlapping bands
			color *= 0.42 + 0.58 * smoothstep(0.0, 0.35, fract(rest.y * 17.0));
		}
	} else if (stuff == METAL && !tribal) {
		color = mix(color, color * vec3(1.15, 0.80, 0.42), step(0.7, chance));  // some helmets are bronze
	}
	color *= mix(1.0, tribal ? 0.8 : 0.5, look.y) * (0.72 + 0.4 * luck);
	float grime = noise(rest * 9.0 + luck * 50.0);
	float mud = smoothstep(0.75, 0.0, rest.y) * 0.75 + 0.25 * grime;
	color = mix(color, vec3(0.085, 0.060, 0.036), clamp(mud * (0.45 + 0.6 * grime), 0.0, 0.85));
	float splash = 0.6 * noise(rest * 7.0 + luck * 90.0) + 0.4 * noise(rest * 23.0 + luck * 30.0);
	float wet = smoothstep(0.0, 0.06, blood * 0.75 - splash + 0.12) * step(0.01, blood);
	color = mix(color, vec3(0.150, 0.008, 0.005) * (0.4 + 1.0 * grime), wet * 0.88);
	ALBEDO = color;
	ROUGHNESS = mix(mix(0.9, 0.38, look.y), 0.5, wet);
	SPECULAR = mix(mix(0.15, 0.8, look.y * (1.0 - 0.5 * grime)), 0.3, wet);
	MIST;
}
