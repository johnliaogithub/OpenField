shader_type spatial;
// The horses of a whole troop of cavalry: each is the first half of his rider's
// model and moves with him (see posed.gdshaderinc), so it needs no data of its own.
render_mode cull_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"
#include "noise.gdshaderinc"
#include "posed.gdshaderinc"
#include "hide.gdshaderinc"

const int COATS = 6;
uniform sampler2D skin : source_color, filter_linear_mipmap;
uniform vec3 coats[COATS] : source_color;
uniform vec3 points[COATS] : source_color;
uniform float dapples[COATS];
uniform float socks[COATS];
uniform vec3 cloth : source_color;

void fragment() {
	int which = int(fract(luck * 17.3) * float(COATS));
	float shine;
	vec3 color = hide(texture(skin, UV).rgb, int(tag.x + 0.5), rest, coats[which], points[which],
		dapples[which], socks[which] > 0.5, cloth, shine);
	color *= 0.85 + 0.3 * luck;
	float splash = 0.6 * noise(rest * 5.0 + luck * 90.0) + 0.4 * noise(rest * 19.0 + luck * 30.0);
	float wet = smoothstep(0.0, 0.06, blood * 0.6 - splash + 0.12) * step(0.01, blood);
	color = mix(color, vec3(0.120, 0.008, 0.005), wet * 0.85);
	if (!FRONT_FACING) NORMAL = -NORMAL;
	ALBEDO = color;
	ROUGHNESS = mix(0.75 - shine * 0.6, 0.5, wet);
	SPECULAR = shine;
	MIST;
}
