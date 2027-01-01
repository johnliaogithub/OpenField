// A horse's coat, tack and dirt, for one horse (horse.gdshader) or many
// (mount.gdshader). Needs noise.gdshaderinc.
const int LEATHER = 1, COAT = 5, HEAD = 6;

float band(float at, float middle, float half_width) {
	return 1.0 - smoothstep(half_width * 0.8, half_width, abs(at - middle));
}

// `spot`: where this is on the resting horse. `mane`: and tail and legs. `spotty`:
// patches of paler hair. `socked`: white feet. `blanket`: what's under the saddle.
// (Named unlike the uniforms, or they'd clash.)
vec3 hide(vec3 own, int part, vec3 spot, vec3 hair, vec3 mane, float spotty, bool socked, vec3 blanket, out float shine) {
	vec3 color = own;
	shine = 0.15;
	const vec3 HIDE = vec3(0.075, 0.040, 0.020);
	if (part == LEATHER) {
		color = HIDE * (0.7 + 0.6 * noise(spot * 40.0));
		shine = 0.35;
	} else if (part == COAT || part == HEAD) {
		// The picture is a bay: brown, with black points and white socks.
		float light = dot(own, vec3(0.3, 0.6, 0.1));
		float brown = smoothstep(0.012, 0.05, own.r - own.b);
		float white = smoothstep(0.25, 0.5, own.b);
		float spots = spotty * smoothstep(0.45, 0.75, noise(spot * 11.0)) * brown;
		color = mix(mane * (0.4 + 5.0 * light), hair * (0.35 + 2.4 * light), brown);
		color = mix(color, vec3(0.42, 0.41, 0.39), spots * 0.35);
		color = mix(color, socked ? own * 0.7 : mane, white);
		shine = 0.25;
		if (part == COAT) {
			// A saddle blanket with a border, and the girth that holds it on.
			vec2 at = vec2(spot.z + 0.03, spot.y);
			float inside = min(0.33 - abs(at.x), at.y - 0.98);
			float girth = band(spot.z, 0.12, 0.035) * step(at.y, 0.99);
			color = mix(color, HIDE, girth);
			if (inside > 0.0) {
				color = inside < 0.035 ? vec3(0.42, 0.27, 0.07) : blanket * (0.7 + 0.5 * noise(spot * 60.0));
				shine = 0.05;
			}
		} else {
			// Down his face from the poll to the nose, 0 to 1.
			float down = dot(spot - vec3(0.0, 1.866, 0.915), vec3(0.0, -0.73, 0.68)) / 0.53;
			float behind = dot(spot - vec3(0.0, 1.866, 0.915), vec3(0.0, 0.68, 0.73));
			float strap = band(down, 0.72, 0.03) + band(down, 0.20, 0.022);
			strap += band(behind, -0.02, 0.012) * step(0.18, down) * step(down, 0.72);
			color = mix(color, HIDE, min(strap, 1.0));
		}
		float grime = noise(spot * 9.0);
		color = mix(color, vec3(0.085, 0.060, 0.036), smoothstep(0.8, 0.0, spot.y) * (0.35 + 0.5 * grime));
	}
	return color;
}
