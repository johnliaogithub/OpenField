shader_type spatial;

uniform sampler2D blotches : repeat_enable, filter_linear_mipmap_anisotropic;
varying vec3 world;

void vertex() {
	world = VERTEX;
}

void fragment() {
	float broad = texture(blotches, world.xz / 170.0).r;
	float fine = texture(blotches, world.xz / 23.0).r;
	float grain = texture(blotches, world.xz / 5.0).r;
	vec3 grass = mix(vec3(0.125, 0.135, 0.055), vec3(0.255, 0.225, 0.110), broad);
	grass *= 0.72 + 0.56 * fine;
	vec3 sand = vec3(0.50, 0.41, 0.25) * (0.8 + 0.4 * grain);
	vec3 earth = vec3(0.30, 0.21, 0.12) * (0.75 + 0.5 * grain);
	vec3 color = mix(grass, earth, smoothstep(0.25, 0.75, COLOR.g + (fine - 0.5) * 0.7) * 0.9);
	color = mix(color, sand, smoothstep(0.3, 0.7, COLOR.r + (fine - 0.5) * 0.6));
	ALBEDO = color * (0.85 + 0.3 * grain);
	ROUGHNESS = 1.0;
	SPECULAR = 0.1;
}
