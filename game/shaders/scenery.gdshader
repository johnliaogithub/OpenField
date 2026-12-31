shader_type spatial;
// The art pack is painted in toy colours: this weathers them.

#include "mist.gdshaderinc"

uniform sampler2D paint : source_color, filter_linear_mipmap;

void fragment() {
	vec3 own = texture(paint, UV).rgb;
	float grey = dot(own, vec3(0.3, 0.6, 0.1));
	ALBEDO = mix(vec3(grey), own, 0.45) * vec3(0.50, 0.46, 0.40);
	ROUGHNESS = 1.0;
	SPECULAR = 0.1;
	MIST;
}
