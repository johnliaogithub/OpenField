shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

#include "mist.gdshaderinc"

uniform vec3 tint : source_color;

void fragment() {
	// The head has UV.x below zero and is solid; the tail is moving dashes.
	float dash = UV.x < 0.0 ? 1.0 : step(0.42, fract(UV.x / 6.0 - TIME * 0.7));
	ALBEDO = tint;
	ALPHA = dash * 0.8;
	MIST;
}
