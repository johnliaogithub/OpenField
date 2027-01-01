shader_type spatial;
// One horse, posed from horse.res like the soldiers, with a coat of any colour.
render_mode cull_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"
#include "noise.gdshaderinc"
#include "hide.gdshaderinc"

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

void fragment() {
	float shine;
	ALBEDO = hide(texture(skin, UV).rgb, int(stuff + 0.5), rest, coat, points, dapple, socks, cloth, shine);
	if (!FRONT_FACING) NORMAL = -NORMAL;
	ROUGHNESS = 0.75 - shine * 0.6;
	SPECULAR = shine;
	MIST;
}
