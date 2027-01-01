shader_type spatial;
// A soldier's looks. How he moves is in posed.gdshaderinc.
render_mode cull_disabled, skip_vertex_transform;

#include "mist.gdshaderinc"
#include "noise.gdshaderinc"
#include "posed.gdshaderinc"

uniform sampler2D skin : source_color, filter_linear;
// Four of each, chosen by luck or by Century.
uniform vec3 cloths[4] : source_color;
uniform vec3 boards[4] : source_color;
uniform vec3 trims[4] : source_color;  // what's painted on the shields
uniform vec3 hairs[4] : source_color;

const int CLOTH = 1, BOARD = 2, BOARD_BACK = 3, SKIN = 4, HAIR = 5, ARMOUR = 6, METAL = 7, LEGS = 8, MAIL = 9;

void fragment() {
	vec3 own = texture(skin, UV).rgb;
	int stuff = int(tag.x + 0.5);
	// Independent choices from one number.
	int pick_a = int(fract(luck * 7.31) * 4.0);
	int pick_b = int(fract(luck * 23.7) * 4.0);
	float chance = fract(luck * 61.3);
	int century = int(kind + 0.5) >> 7;
	bool back = stuff == BOARD_BACK;
	if (stuff == BOARD && !FRONT_FACING) {  // seen from behind: bare wood
		own = vec3(0.16, 0.09, 0.045);
		back = true;
	} else if (!FRONT_FACING) {  // simplifying turned some triangles over
		NORMAL = -NORMAL;  // undoes Godot's own flip
	}
	vec3 color = own;
	float redness = smoothstep(0.35, 0.7, 1.0 - own.g / max(own.r, 0.001));
	if (stuff == CLOTH) {  // only the dye changes, not the hem's yellow or the mail
		vec3 dye = cloths[tag.y > 0.5 ? 0 : pick_a] * (tribal ? 0.5 + 1.6 * own.r : 0.35 + 2.2 * own.r);
		color = mix(own, dye, look.x * redness);
		if (tribal) color *= mix(0.55, 1.0, redness);  // dull iron rings
	} else if (stuff == BOARD && !back) {
		if (tribal) {
			vec2 at = tag.yz - 0.5;
			float turn = atan(at.y, at.x) + luck * 6.28;
			float pattern = pick_b == 0 ? 0.0 : pick_b == 1 ? step(0.0, sin(turn * 2.0))
				: pick_b == 2 ? step(0.0, sin(turn)) : step(0.35, length(at));
			color = mix(boards[pick_a], trims[pick_b], pattern) * (0.8 + 0.8 * dot(own, vec3(0.33)));
			color = mix(color, own, 0.2 + 0.6 * smoothstep(0.66, 0.74, noise(vec3(at * 9.0, luck * 40.0))));  // worn to the wood
		} else {
			vec3 field = boards[century % 4] * (0.35 + 2.2 * own.r);
			color = mix(trims[century % 4] * (0.3 + 0.9 * own.r), field, redness);
			color *= 0.75 + 0.35 * chance;
		}
	} else if (stuff == SKIN) {
		color *= mix(vec3(0.80, 0.74, 0.70), vec3(1.12, 1.05, 1.02), fract(luck * 13.7));
	} else if (stuff == HAIR) {
		color = hairs[pick_b] * (0.5 + 0.7 * smoothstep(0.0, tribal ? 0.5 : 0.1, dot(own, vec3(0.33))));
	} else if (stuff == LEGS) {
		color *= mix(vec3(1.0), cloths[pick_b] * 9.0, 0.5) * 0.8;
	} else if (stuff == MAIL || (stuff == ARMOUR && rest.y > 0.9 && rest.y < 1.42)) {
		if (stuff == MAIL || chance < 0.35) {  // a shirt of mail
			vec2 ring = fract(vec2(rest.x + rest.z, rest.y) * 60.0 + vec2(0.0, 0.5 * step(0.5, fract((rest.x + rest.z) * 30.0)))) - 0.5;
			color *= vec3(0.40, 0.39, 0.37) * (0.55 + 1.3 * smoothstep(0.5, 0.2, abs(length(ring) - 0.3) * 4.0));
		} else {  // plates: worn steel in overlapping bands
			color *= 0.42 + 0.58 * smoothstep(0.0, 0.35, fract(rest.y * 17.0));
		}
	} else if (stuff == METAL && !tribal) {
		color = mix(color, color * vec3(1.15, 0.80, 0.42), step(0.7, chance));  // some helmets are bronze
	}
	color *= mix(1.0, tribal ? 0.8 : 0.5, look.y) * (0.72 + 0.4 * luck);
	float grime = noise(rest * 9.0 + luck * 50.0);
	float mud = smoothstep(0.75, 0.0, rest.y) * 0.75 + 0.25 * grime;
	color = mix(color, vec3(0.085, 0.060, 0.036), clamp(mud * (0.45 + 0.6 * grime), 0.0, 0.85));
	float splash = 0.6 * noise(rest * 7.0 + luck * 90.0) + 0.4 * noise(rest * 23.0 + luck * 30.0);
	float wet = smoothstep(0.0, 0.06, blood * 0.75 - splash + 0.12) * step(0.01, blood);
	color = mix(color, vec3(0.150, 0.008, 0.005) * (0.4 + 1.0 * grime), wet * 0.88);
	ALBEDO = color;
	ROUGHNESS = mix(mix(0.9, 0.38, look.y), 0.5, wet);
	SPECULAR = mix(mix(0.15, 0.8, look.y * (1.0 - 0.5 * grime)), 0.3, wet);
	MIST;
}
