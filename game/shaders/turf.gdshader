shader_type spatial;
// One patch of tufts that stays with the camera: each tuft jumps to the other
// edge as the camera passes it, so a few thousand cover the whole field.
render_mode cull_disabled, shadows_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"

uniform sampler2D lie : repeat_disable, filter_linear;  // height, how grassy
uniform vec2 lie_from;
uniform float lie_size;
uniform sampler2D wear : repeat_disable, filter_linear;
uniform vec2 wear_from;
uniform vec2 wear_size;
uniform vec2 middle;
uniform float span;
varying float up;
varying float shade;

void vertex() {
	vec2 root = MODEL_MATRIX[3].xz;
	root += span * floor((middle - root) / span + 0.5);
	vec2 ground = textureLod(lie, (root - lie_from) / lie_size, 0.0).rg;
	float worn = textureLod(wear, (-root.yx - wear_from) / wear_size, 0.0).r;
	float luck = fract(sin(dot(floor(root * 4.0), vec2(12.99, 78.23))) * 43758.5);
	float patchy = 0.5 + 0.5 * sin(root.x * 0.31 + 2.0 * sin(root.y * 0.17)) * sin(root.y * 0.27);
	float size = ground.g * (0.45 + 0.75 * patchy) * (1.0 - smoothstep(0.05, 0.35, worn));
	size *= 1.0 - smoothstep(0.36, 0.5, length(root - middle) / span);
	up = VERTEX.y;
	shade = 0.7 + 0.6 * luck;
	vec3 blade = mat3(MODEL_MATRIX) * VERTEX * size;
	blade.x += up * up * 0.07 * size * sin(TIME * 1.7 + root.x * 0.13 + root.y * 0.1);
	VERTEX = (VIEW_MATRIX * vec4(vec3(root.x, ground.r - 0.03, root.y) + blade, 1.0)).xyz;
}

void fragment() {
	ALBEDO = mix(vec3(0.095, 0.102, 0.043), vec3(0.290, 0.250, 0.122), up) * shade;
	NORMAL = normalize((VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
	MIST;
}
