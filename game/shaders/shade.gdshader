shader_type spatial;
// The dark patch under each soldier: two triangles in his own mesh, placed by
// the same numbers (see soldier.gdshader), so it costs no extra data.
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_never, skip_vertex_transform, fog_disabled;

#include "mist.gdshaderinc"

uniform sampler2D lie : repeat_disable, filter_linear;  // height of the ground
uniform vec2 lie_from;
uniform float lie_size;
uniform float share;
uniform float elapsed;
uniform float fall_row;
uniform float bulk = 1.0;  // a horse's is bigger
uniform bool cast;  // stands in for a real shadow, so it leans away from the sun
varying vec2 corner;
varying float dark;

const vec2 AWAY = vec2(-0.682, -0.731);  // the sun in main.gd, seen from above

void vertex() {
	mat4 rows = transpose(MODEL_MATRIX);
	vec3 now = mix(rows[0], rows[1], share).xyz;
	vec4 clip = rows[2];
	float fallen = abs(clip.x - fall_row) < 0.5 ? clamp((clip.z + elapsed * clip.w) / abs(clip.y), 0.0, 1.0) : 0.0;
	corner = VERTEX.xz;
	vec2 size = mix(cast ? vec2(0.42, 0.95) : vec2(0.5), vec2(0.95), fallen) * bulk;
	float shift = cast ? mix(0.6, 0.1, fallen) * bulk : 0.0;
	vec2 spot = AWAY * (corner.y * size.y + shift) + vec2(-AWAY.y, AWAY.x) * corner.x * size.x;
	spot += now.xz;
	float ground = textureLod(lie, (spot - lie_from) / lie_size, 0.0).r;
	VERTEX = (VIEW_MATRIX * vec4(spot.x, ground + 0.03, spot.y, 1.0)).xyz;
	VERTEX *= 0.998;  // a little nearer, so distant patches don't flicker
	dark = mix(0.62, 0.5, fallen);
}

void fragment() {
	ALBEDO = vec3(0.012, 0.010, 0.008);
	ALPHA = dark * (1.0 - smoothstep(0.35, 1.0, length(corner))) * (1.0 - MIST_HERE);
}
