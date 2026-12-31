shader_type spatial;
// Everything a soldier does between two steps of the battle happens here, so
// ten thousand men cost the processor nothing per frame. Each man's instance
// "transform" isn't one: it holds twelve numbers written by army.gd.
//   row 0: where he was (x, y, z), which way he faced
//   row 1: where he's going,       which way he'll face
//   row 2: his clip's first row in `poses`, its length (negative: play once),
//          the frame he was on at the step, frames per second
// INSTANCE_CUSTOM: luck, blood on him, size, and the row of the pose to blend
// from plus one (0: his clip hasn't changed this step).
render_mode cull_disabled, skip_vertex_transform;

uniform sampler2D poses : filter_nearest, repeat_disable;
uniform sampler2D skin : source_color, filter_linear;
uniform vec3 team : source_color;
uniform float share;  // how far between the two steps
uniform float elapsed;  // seconds since the step arrived
uniform vec2 lone_clip;  // set for a single man with an ordinary transform
varying vec2 look;  // share of team colour, shine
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
	if (lone) clip = vec4(lone_clip, 0.0, 0.0);
	float frame = lone ? TIME * 45.0 : clip.z + elapsed * clip.w;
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
	float size = INSTANCE_CUSTOM.z;
	if (lone) {
		now = MODEL_MATRIX[3];
		turn = mat3(MODEL_MATRIX);
		size = 1.0;
	}
	vec3 world = now.xyz + turn * (bones * vec4(VERTEX, 1.0)).xyz * size;
	rest = VERTEX;
	VERTEX = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	NORMAL = normalize(mat3(VIEW_MATRIX) * turn * mat3(bones) * NORMAL);
	look = UV2;
	luck = lone ? 0.5 : INSTANCE_CUSTOM.x;
	blood = lone ? 0.0 : INSTANCE_CUSTOM.y;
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

void fragment() {
	vec3 own = texture(skin, UV).rgb;
	bool shield = look.x > 0.9 && look.x < 0.98;
	if (shield && !FRONT_FACING) {  // seen from behind: bare wood
		own = vec3(0.16, 0.09, 0.045);
	} else if (!FRONT_FACING) {  // simplifying turned some triangles over
		NORMAL = -NORMAL;  // undoes Godot's own flip
	}
	// Only the red dye changes with the side; painted yellow stays yellow.
	float dyed = look.x * smoothstep(0.35, 0.7, 1.0 - own.g / max(own.r, 0.001));
	vec3 color = mix(own, team * (0.35 + 2.2 * own.r), dyed);
	// Plate armour: worn steel in overlapping bands.
	float trunk = step(0.95, look.y) * step(0.9, rest.y) * step(rest.y, 1.42);
	color *= mix(1.0, 0.42 + 0.58 * smoothstep(0.0, 0.35, fract(rest.y * 17.0)), trunk);
	color *= mix(1.0, 0.5, look.y) * (0.72 + 0.4 * luck);
	float grime = noise(rest * 9.0 + luck * 50.0);
	float mud = smoothstep(0.75, 0.0, rest.y) * 0.75 + 0.25 * grime;
	color = mix(color, vec3(0.085, 0.060, 0.036), clamp(mud * (0.45 + 0.6 * grime), 0.0, 0.85));
	float splash = 0.6 * noise(rest * 7.0 + luck * 90.0) + 0.4 * noise(rest * 23.0 + luck * 30.0);
	float wet = smoothstep(0.0, 0.06, blood * 0.75 - splash + 0.12) * step(0.01, blood);
	color = mix(color, vec3(0.150, 0.008, 0.005) * (0.4 + 1.0 * grime), wet * 0.88);
	ALBEDO = color;
	ROUGHNESS = mix(mix(0.9, 0.38, look.y), 0.5, wet);
	SPECULAR = mix(mix(0.15, 0.8, look.y * (1.0 - 0.5 * grime)), 0.3, wet);
}
