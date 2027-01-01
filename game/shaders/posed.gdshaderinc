// Included by soldier.gdshader and mount.gdshader, which draw the same crowd.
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

uniform sampler2D poses : filter_nearest, repeat_disable;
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
	frame = clip.y < 0.0 ? clamp(frame, 0.0, count - 1.01) : mod(frame, count);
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
