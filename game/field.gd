class_name Field
extends Node3D
## The ground and everything standing on it. Decoration only: the battle in
## Python knows nothing about hills or trees.
##
## The simulation is flat: +x is the way the player's army faces, +y its left.
## Here that becomes -Z (into the screen) and -X.

const HALF := 560.0
const CELL := 3.5
const CENTRE := Vector2(90, 0)
const WATER_LEVEL := -1.1

var _river_y := PackedFloat32Array()  # the river's y at each metre of x, from -HALF - 100
var _hill := Vector2(1e6, 0)
var _noise := FastNoiseLite.new()
var _far_noise := FastNoiseLite.new()
var _random := RandomNumberGenerator.new()


func at(x: float, y: float, above := 0.0) -> Vector3:
	return Vector3(-y, height(x, y) + above, -x)


func _river_distance(x: float, y: float) -> float:
	if _river_y.is_empty():
		return 1e6
	var i := clampi(int(x + HALF + 100.0), 0, _river_y.size() - 1)
	return absf(y - _river_y[i])


func height(x: float, y: float) -> float:
	var dx := (x - _hill.x) / 36.0
	var dy := (y - _hill.y) / 46.0
	var rise := 9.0 * exp(-(dx * dx + dy * dy))
	var from_centre := Vector2(x - CENTRE.x, (y - CENTRE.y) * 1.15).length()
	if from_centre > 215.0:
		var far := smoothstep(215.0, 480.0, from_centre)
		rise += far * (16.0 + 46.0 * (_far_noise.get_noise_2d(x, y) + 0.35))
	var river := _river_distance(x, y)
	rise *= smoothstep(12.0, 70.0, river) if river < 70.0 else 1.0
	return rise - 3.2 * (1.0 - smoothstep(6.0, 14.0, river))


func build(welcome: Dictionary, quality: int) -> void:
	_random.seed = 7
	_noise.frequency = 0.02
	_far_noise.frequency = 0.006
	var places := {}
	for place: Dictionary in welcome.places:
		places[place.name] = Vector2(place.x, place.y)
	if places.has("hill"):
		_hill = places.hill
	_trace_river(welcome.river)
	var farm: Vector2 = places.get("farm", Vector2(1e6, 0))
	var camp: Vector2 = Vector2(welcome.headquarters[0], welcome.headquarters[1])
	_build_ground(farm, camp)
	_build_water()
	if places.has("farm"):
		_build_farm(farm)
	_build_camp(camp)
	_build_woods()
	if quality > 0:
		_build_grass(14000 if quality == 1 else 42000)


func _trace_river(points: Array) -> void:
	if points.size() < 2:
		return
	var curve := Curve.new()
	var low := -HALF - 100.0
	var span := 2.0 * HALF + 300.0
	curve.min_value = -1000
	curve.max_value = 1000
	for point: Array in points:
		curve.add_point(Vector2((float(point[0]) - low) / span, float(point[1])))
	for i in range(1, curve.point_count - 1):
		var a := curve.get_point_position(i - 1)
		var b := curve.get_point_position(i + 1)
		curve.set_point_left_tangent(i, (b.y - a.y) / (b.x - a.x))
		curve.set_point_right_tangent(i, (b.y - a.y) / (b.x - a.x))
	for i in int(span):
		_river_y.append(curve.sample(i / span))


func _build_ground(farm: Vector2, camp: Vector2) -> void:
	var side := int(2 * HALF / CELL) + 1
	var points := PackedVector3Array()
	var colors := PackedColorArray()
	var indices := PackedInt32Array()
	points.resize(side * side)
	colors.resize(side * side)
	for row in side:
		for column in side:
			var x := CENTRE.x + HALF - row * CELL
			var y := CENTRE.y + HALF - column * CELL
			var i := row * side + column
			points[i] = at(x, y)
			var sand := 1.0 - smoothstep(9.0, 17.0, _river_distance(x, y))
			var yard := Vector2((x - camp.x) / 17.0, (y - camp.y) / 42.0)
			var lane := Vector2((x - farm.x) / 24.0, (y - farm.y) / 30.0)
			var worn := 1.0 - smoothstep(0.7, 1.15, yard.length())
			worn = maxf(worn, 0.55 * (1.0 - smoothstep(0.5, 1.2, lane.length())))
			colors[i] = Color(sand, worn, 0)
	for row in side - 1:
		for column in side - 1:
			var i := row * side + column
			indices.append_array([i, i + 1, i + side, i + 1, i + side + 1, i + side])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_COLOR] = colors
	arrays[Mesh.ARRAY_INDEX] = indices
	var tool := SurfaceTool.new()
	tool.create_from_arrays(arrays)
	tool.generate_normals()
	var blotches := NoiseTexture2D.new()
	blotches.noise = FastNoiseLite.new()
	blotches.noise.fractal_octaves = 5
	blotches.seamless = true
	blotches.generate_mipmaps = true
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/ground.gdshader")
	paint.set_shader_parameter("blotches", blotches)
	_show(tool.commit(), paint, Vector3.ZERO, false)


func _build_water() -> void:
	if _river_y.is_empty():
		return
	var plane := PlaneMesh.new()
	plane.size = Vector2(2 * HALF, 2 * HALF)
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/water.gdshader")
	_show(plane, paint, Vector3(-CENTRE.y, WATER_LEVEL, -CENTRE.x), false)


func _show(mesh: Mesh, paint: Material, where: Vector3, shadow := true) -> MeshInstance3D:
	var shown := MeshInstance3D.new()
	shown.mesh = mesh
	shown.material_override = paint
	shown.position = where
	if not shadow:
		shown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(shown)
	return shown


## One model from the art pack, `tall` metres high.
func _place(model: String, x: float, y: float, tall: float, turn := 0.0) -> void:
	var scene: Node3D = load("res://art/scenery/%s.gltf" % model).instantiate()
	scene.scale = Vector3.ONE * tall / _box(scene).size.y
	scene.rotation.y = turn
	scene.position = at(x, y, -0.1)
	add_child(scene)


func _box(scene: Node3D) -> AABB:
	var box := AABB()
	for part: MeshInstance3D in scene.find_children("*", "MeshInstance3D", true, false):
		var own := part.transform * part.mesh.get_aabb()
		box = own if box.size == Vector3.ZERO else box.merge(own)
	if scene is MeshInstance3D:
		box = scene.mesh.get_aabb()
	return box


func _build_farm(farm: Vector2) -> void:
	_place("building_home_A_red", farm.x - 14, farm.y - 14, 7.5, 0.4)
	_place("building_home_B_red", farm.x + 8, farm.y - 26, 8.0, -0.7)
	_place("building_windmill_red", farm.x - 22, farm.y - 38, 15.0, 0.6)
	_place("building_well_red", farm.x - 5, farm.y - 8, 2.8)
	_place("wheelbarrow", farm.x - 6, farm.y - 18, 1.3, 1.1)
	for i in 5:
		_place("sack", farm.x - 9 + i * 0.9, farm.y - 21 - (i % 2), 0.9, i)
	var stalks := PackedVector3Array()
	for plot: Rect2 in [Rect2(14, 6, 26, 24), Rect2(-24, 8, 26, 24)]:
		for row in 24:
			for column in 90:
				var x := farm.x + plot.position.x + column * plot.size.x / 90.0
				stalks.append(Vector3(x, farm.y + plot.position.y + row * plot.size.y / 24.0, 1.1))
	_scatter(_blade_mesh(0.16), stalks, Color(0.83, 0.67, 0.30), 0.12)


func _build_camp(camp: Vector2) -> void:
	for row in 3:
		for column: int in [-4, -3, -2, 2, 3, 4]:
			_place("tent", camp.x - 9 + row * 9.0, camp.y + column * 9.0, 3.0, PI)
	_place("weaponrack", camp.x + 6, camp.y + 9, 1.8)
	_place("weaponrack", camp.x + 6, camp.y - 9, 1.8)
	for i in 4:
		_place("barrel", camp.x - 7 + i * 1.5, camp.y + 8, 1.2)
		_place("crate_A_big", camp.x - 7 + i * 1.8, camp.y - 8, 1.3, i)


func _build_woods() -> void:
	var kinds := {"tree_single_A": [], "tree_single_B": [], "rock_single_A": [], "rock_single_C": []}
	for i in 2600:
		var x := CENTRE.x + _random.randf_range(-HALF, HALF) * 0.95
		var y := CENTRE.y + _random.randf_range(-HALF, HALF) * 0.95
		var clear := Vector2((x - CENTRE.x) / 200.0, (y - CENTRE.y) / 165.0).length()
		if clear < 1.0 or _river_distance(x, y) < 20.0:
			continue
		if _noise.get_noise_2d(x * 0.8, y * 0.8) < 0.02 and i % 9:
			continue
		var tree: String = "tree_single_A" if i % 3 else "tree_single_B"
		kinds[tree].append(Vector3(x, y, _random.randf_range(7.0, 12.0)))
	for i in 90:
		var x := _random.randf_range(-150.0, 330.0)
		var side := 1.0 if i % 2 else -1.0
		var bank := _river_y[int(x + HALF + 100.0)] if _river_y else 1e6
		var kind: String = "rock_single_A" if i % 3 else "rock_single_C"
		kinds[kind].append(Vector3(x, bank + side * _random.randf_range(10.0, 14.0), _random.randf_range(0.4, 1.1)))
	for kind: String in kinds:
		var model: Node3D = load("res://art/scenery/%s.gltf" % kind).instantiate()
		var part: MeshInstance3D = (
			model if model is MeshInstance3D else model.find_children("*", "MeshInstance3D", true, false)[0]
		)
		_scatter(part.mesh, PackedVector3Array(kinds[kind]), Color.WHITE, 0.0, true)
		model.free()


func _build_grass(count: int) -> void:
	var tufts := PackedVector3Array()
	for i in count:
		var x := _random.randf_range(-140.0, 330.0)
		var y := _random.randf_range(-190.0, 190.0)
		if _river_distance(x, y) > 14.0 and _noise.get_noise_2d(x * 2, y * 2) > -0.15:
			tufts.append(Vector3(x, y, _random.randf_range(0.25, 0.7)))
	_scatter(_blade_mesh(0.22), tufts, Color(0.40, 0.49, 0.20), 0.10)


## Many copies in one draw call. Each spot is (x, y, height in metres).
func _scatter(mesh: Mesh, spots: PackedVector3Array, tint: Color, sway: float, solid := false) -> void:
	var many := MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.mesh = mesh
	many.instance_count = spots.size()
	var tall := mesh.get_aabb().size.y
	for i in spots.size():
		var spot := spots[i]
		var turned := Basis(Vector3.UP, _random.randf() * TAU).scaled(Vector3.ONE * spot.z / tall)
		many.set_instance_transform(i, Transform3D(turned, at(spot.x, spot.y, -0.05)))
	var shown := MultiMeshInstance3D.new()
	shown.multimesh = many
	if not solid:
		var paint := ShaderMaterial.new()
		paint.shader = preload("res://shaders/grass.gdshader")
		paint.set_shader_parameter("tint", tint)
		paint.set_shader_parameter("sway", sway)
		shown.material_override = paint
		shown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(shown)


func _blade_mesh(width: float) -> ArrayMesh:
	var points := PackedVector3Array()
	for i in 3:
		var across := Vector3(cos(i * 2.1), 0, sin(i * 2.1)) * width
		var root := Vector3(sin(i * 4.0), 0, cos(i * 4.0)) * width
		points.append_array([root - across, root + across, root * 1.8 + Vector3.UP])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh
