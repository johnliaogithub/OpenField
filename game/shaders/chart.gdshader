shader_type canvas_item;
// The General's map: bare parchment wherever he hasn't been.

uniform sampler2D known : filter_linear;

void fragment() {
	COLOR = mix(vec4(0.80, 0.73, 0.58, 1.0), texture(TEXTURE, UV), smoothstep(0.2, 0.8, texture(known, UV).r));
}
