class_name Mist
extends RefCounted
## Sets the mist that every shader on the field shares (shaders/mist.gdshaderinc).


## `clear`: ground in battle x and y with no mist on it. `reach`: metres outside
## it where the mist starts, and where nothing can be seen any more.
static func set_wall(clear: Rect2, reach: Vector2) -> void:
	var middle := clear.get_center()
	RenderingServer.global_shader_parameter_set("mist_box", Vector4(-middle.y, -middle.x, clear.size.y / 2, clear.size.x / 2))
	RenderingServer.global_shader_parameter_set("mist_reach", reach)


static func sky() -> Sky:
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/mist_sky.gdshader")
	var sky := Sky.new()
	sky.sky_material = paint
	return sky
