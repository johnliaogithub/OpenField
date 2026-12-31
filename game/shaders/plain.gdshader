shader_type spatial;
render_mode cull_disabled;

#include "mist.gdshaderinc"

uniform vec3 tint : source_color = vec3(1.0);

void fragment() {
	ALBEDO = tint * COLOR.rgb;
	ROUGHNESS = 1.0;
	SPECULAR = 0.1;
	MIST;
}
