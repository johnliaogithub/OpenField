shader_type sky;
// Level with the ground the sky is exactly the mist, so nothing shows against it.

global uniform vec3 mist_color;

void sky() {
	vec3 light = mist_color * mix(vec3(1.0), vec3(1.12, 1.15, 1.2), smoothstep(0.25, 0.9, EYEDIR.y));
	// This renderer shows a sky's colour as it is, but brightens everything else.
	COLOR = mix(1.055 * pow(light, vec3(1.0 / 2.4)) - 0.055, light * 12.92, step(light, vec3(0.0031)));
}
