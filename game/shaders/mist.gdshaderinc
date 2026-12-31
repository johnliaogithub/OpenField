// Mist and distant haze, shared by everything on the field so it all fades
// alike. The numbers are set for the whole game at once (see mist.gd).
global uniform vec4 mist_box;  // ground that stays clear: middle x and z, half its size
global uniform vec2 mist_reach;  // metres outside the box: where mist starts, where it's solid
global uniform vec3 mist_color;

float mist_at(vec2 spot, float far) {
	vec2 outside = max(abs(spot - mist_box.xy) - mist_box.zw, 0.0);
	float seen = 1.0 - smoothstep(mist_reach.x, mist_reach.y, length(outside));
	return 1.0 - seen * exp(-far * 0.0009);
}

// Put this last in fragment().
#define MIST_HERE mist_at((INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xz, length(VERTEX))
#define MIST FOG = vec4(mist_color, MIST_HERE)
