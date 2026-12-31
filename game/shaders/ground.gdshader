shader_type spatial;

#include "mist.gdshaderinc"

uniform sampler2D blotches : repeat_enable, filter_linear_mipmap_anisotropic;
uniform sampler2D wear : repeat_disable, filter_linear;  // see Field.trample
uniform vec2 wear_from;
uniform vec2 wear_size;
varying vec3 world;

void vertex() {
	world = VERTEX;
}

void fragment() {
	vec2 at = world.xz;
	float broad = texture(blotches, at / 170.0).r;
	float fine = texture(blotches, at / 23.0).r;
	float grain = texture(blotches, at / 5.0).r;
	// Clods and stubble: only near enough to see, the mipmaps blur it away.
	float clod = texture(blotches, at.yx / 1.7).r;
	vec3 grass = mix(vec3(0.135, 0.143, 0.062), vec3(0.275, 0.240, 0.122), broad);
	grass *= 0.72 + 0.56 * fine;
	vec3 sand = vec3(0.33, 0.27, 0.17) * (0.8 + 0.4 * grain);
	vec3 earth = vec3(0.20, 0.145, 0.088) * (0.75 + 0.5 * grain);
	// Bare earth shows through thin grass, and feet churn the rest to mud.
	float worn = texture(wear, (-at.yx - wear_from) / wear_size).r;
	float bare = COLOR.g + 0.45 * smoothstep(0.55, 0.8, clod * 0.6 + grain * 0.4);
	vec3 color = mix(grass, earth, smoothstep(0.25, 0.75, bare + (fine - 0.5) * 0.7) * 0.9);
	float mud = smoothstep(0.12, 0.5, worn + (clod - 0.5) * 0.5 * step(0.01, worn));
	color = mix(color, vec3(0.085, 0.058, 0.036) * (0.6 + 0.8 * grain), mud * 0.92);
	color = mix(color, sand, smoothstep(0.3, 0.7, COLOR.r + (fine - 0.5) * 0.6));
	ALBEDO = color * (0.85 + 0.3 * grain) * (0.45 + 1.1 * clod);
	// Bumps from how the clods change between pixels: no more texture reads.
	vec3 px = dFdx(VERTEX), py = dFdy(VERTEX);
	vec3 rx = cross(py, NORMAL), ry = cross(NORMAL, px);
	float area = dot(px, rx);
	vec3 slope = sign(area) * (dFdx(clod) * rx + dFdy(clod) * ry) * (0.05 + 0.06 * mud);
	NORMAL = normalize(abs(area) * NORMAL - slope);
	ROUGHNESS = mix(1.0, 0.5, mud * smoothstep(0.6, 0.35, clod));  // puddles
	SPECULAR = mix(0.1, 0.35, mud);
	MIST;
}
