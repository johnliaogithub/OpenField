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
## The part of the field feet can wear down, in battle x and y: one dot a metre.
const WEAR_FROM := Vector2(-150, -200)
const WEAR_SIZE := Vector2i(512, 400)
const WEAR := [0, 3, 2, 5, 3, 0, 0, 1]  # by a man's state, each step
## Grass that follows the camera, by quality: tufts, and metres across.
const TURF := [[7000, 46.0], [16000, 64.0], [36000, 90.0]]
const TURF_CEILING := 70.0  # metres up, where tufts are too small to see

var solids := PackedVector3Array()  # what a horse can't pass: x, y, radius
var trees := PackedVector2Array()

var _river_y := PackedFloat32Array()  # the river's y at each metre of x, from -HALF - 100
var _hill := Vector2(1e6, 0)
var _noise := FastNoiseLite.new()
var _far_noise := FastNoiseLite.new()
var _random := RandomNumberGenerator.new()
var _wear := PackedByteArray()
var _wear_picture: ImageTexture
var _lie: ImageTexture  # height and grassiness of the ground, for the turf
var _turf: MultiMeshInstance3D
var _turf_span := 0.0
var _weathered := ShaderMaterial.new()


func at(x: float, y: float, above := 0.0) -> Vector3:
	return Vector3(-y, height(x, y) + above, -x)


func river_distance(x: float, y: float) -> float:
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
	var river := river_distance(x, y)
	rise *= smoothstep(12.0, 70.0, river) if river < 70.0 else 1.0
	return rise - 3.2 * (1.0 - smoothstep(6.0, 14.0, river))


func build(welcome: Dictionary, quality: int) -> void:
	_random.seed = 7
	_weathered.shader = preload("res://shaders/scenery.gdshader")
	_weathered.set_shader_parameter("paint", preload("res://art/scenery/hexagons_medieval.png"))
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
	_build_turf(TURF[quality][0], TURF[quality][1])


## Feet turn grass to mud. Four floats per man (x, y, state, facing).
func trample(table: PackedFloat32Array) -> void:
	for i in range(0, table.size(), 4):
		var amount: int = WEAR[int(table[i + 2])]
		if amount == 0:
			continue
		var column := int(table[i] - WEAR_FROM.x)
		var row := int(table[i + 1] - WEAR_FROM.y)
		if column >= 0 and column < WEAR_SIZE.x and row >= 0 and row < WEAR_SIZE.y:
			var dot := row * WEAR_SIZE.x + column
			_wear[dot] = mini(255, _wear[dot] + amount)
	_wear_picture.update(_wear_image())


func _wear_image() -> Image:
	return Image.create_from_data(WEAR_SIZE.x, WEAR_SIZE.y, false, Image.FORMAT_R8, _wear)


func show_at(camera: Camera3D) -> void:
	var eye := camera.position
	_turf.visible = eye.y - height(-eye.z, -eye.x) < TURF_CEILING
	if _turf.visible:
		var ahead := -camera.basis.z
		var middle := Vector2(eye.x, eye.z) + Vector2(ahead.x, ahead.z).normalized() * _turf_span * 0.4
		_turf.material_override.set_shader_parameter("middle", middle)


## Lets a shader look up the height of the ground.
func show_lie(paint: ShaderMaterial) -> void:
	paint.set_shader_parameter("lie", _lie)
	paint.set_shader_parameter("lie_from", Vector2(-CENTRE.y - HALF - CELL / 2, -CENTRE.x - HALF - CELL / 2))
	paint.set_shader_parameter("lie_size", _lie.get_width() * CELL)


func _show_wear(paint: ShaderMaterial) -> void:
	paint.set_shader_parameter("wear", _wear_picture)
	paint.set_shader_parameter("wear_from", WEAR_FROM)
	paint.set_shader_parameter("wear_size", Vector2(WEAR_SIZE))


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
	var lie := PackedFloat32Array()
	lie.resize(side * side * 2)
	points.resize(side * side)
	colors.resize(side * side)
	for row in side:
		for column in side:
			var x := CENTRE.x + HALF - row * CELL
			var y := CENTRE.y + HALF - column * CELL
			var i := row * side + column
			points[i] = at(x, y)
			var sand := 1.0 - smoothstep(9.0, 17.0, river_distance(x, y))
			var yard := Vector2((x - camp.x) / 17.0, (y - camp.y) / 42.0)
			var lane := Vector2((x - farm.x) / 24.0, (y - farm.y) / 30.0)
			var worn := 1.0 - smoothstep(0.7, 1.15, yard.length())
			worn = maxf(worn, 0.55 * (1.0 - smoothstep(0.5, 1.2, lane.length())))
			colors[i] = Color(sand, worn, 0)
			lie[i * 2] = points[i].y
			lie[i * 2 + 1] = 1.0 - maxf(sand, worn)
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
	var picture := Image.create_from_data(side, side, false, Image.FORMAT_RGF, lie.to_byte_array())
	picture.convert(Image.FORMAT_RGH)
	_lie = ImageTexture.create_from_image(picture)
	_wear.resize(WEAR_SIZE.x * WEAR_SIZE.y)
	_wear_picture = ImageTexture.create_from_image(_wear_image())
	var blotches := NoiseTexture2D.new()
	blotches.noise = FastNoiseLite.new()
	blotches.noise.fractal_octaves = 5
	blotches.seamless = true
	blotches.generate_mipmaps = true
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/ground.gdshader")
	paint.set_shader_parameter("blotches", blotches)
	_show_wear(paint)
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
	if tall > 2.5:
		var size := _box(scene).size * scene.scale.x
		solids.append(Vector3(x, y, maxf(size.x, size.z) / 2))
	var parts := scene.find_children("*", "MeshInstance3D", true, false)
	if scene is MeshInstance3D:
		parts.append(scene)
	for part: MeshInstance3D in parts:
		part.material_override = _weathered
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
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/grass.gdshader")
	paint.set_shader_parameter("tint", Color(0.62, 0.52, 0.34))
	paint.set_shader_parameter("sway", 0.12)
	_scatter(_blade_mesh(0.16), stalks, paint, false)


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
	var pines: Array[Array] = [[], [], []]
	var dead := []
	var rocks: Array[Array] = [[], []]
	for i in 2600:
		var x := CENTRE.x + _random.randf_range(-HALF, HALF) * 0.95
		var y := CENTRE.y + _random.randf_range(-HALF, HALF) * 0.95
		var clear := Vector2((x - CENTRE.x) / 200.0, (y - CENTRE.y) / 165.0).length()
		if clear < 1.0 or river_distance(x, y) < 20.0:
			continue
		if _noise.get_noise_2d(x * 0.8, y * 0.8) < 0.02 and i % 9:
			continue
		var spot := Vector3(x, y, _random.randf_range(8.0, 17.0))
		trees.append(Vector2(x, y))
		if i % 7:
			pines[i % 3].append(spot)
		else:
			dead.append(spot)
	for i in 90:
		var x := _random.randf_range(-150.0, 330.0)
		var side := 1.0 if i % 2 else -1.0
		var bank := _river_y[int(x + HALF + 100.0)] if _river_y else 1e6
		rocks[i % 2].append(Vector3(x, bank + side * _random.randf_range(10.0, 14.0), _random.randf_range(0.4, 1.3)))
	var paint := Plants.paint()
	for spots in pines:
		_scatter(Plants.pine(_random, false), PackedVector3Array(spots), paint)
	_scatter(Plants.pine(_random, true), PackedVector3Array(dead), paint)
	for spots in rocks:
		_scatter(Plants.rock(_random), PackedVector3Array(spots), paint)


## Tufts for one patch; the shader keeps it in front of the camera.
func _build_turf(count: int, span: float) -> void:
	_turf_span = span
	var many := MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.mesh = _tuft_mesh()
	many.instance_count = count
	for i in count:
		var turned := Basis(Vector3.UP, _random.randf() * TAU).scaled(Vector3(1, _random.randf_range(0.2, 0.5), 1))
		many.set_instance_transform(i, Transform3D(turned, Vector3(_random.randf() * span, 0, _random.randf() * span)))
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/turf.gdshader")
	show_lie(paint)
	paint.set_shader_parameter("span", span)
	_show_wear(paint)
	_turf = MultiMeshInstance3D.new()
	_turf.multimesh = many
	_turf.material_override = paint
	_turf.custom_aabb = AABB(Vector3(-900, -20, -900), Vector3(1800, 100, 1800))
	_turf.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_turf)


## Many copies in one draw call. Each spot is (x, y, height in metres).
func _scatter(mesh: Mesh, spots: PackedVector3Array, paint: Material, shadow := true) -> void:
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
	shown.material_override = paint
	if not shadow:
		shown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(shown)


## Thin blades leaning out from one root.
func _tuft_mesh() -> ArrayMesh:
	var points := PackedVector3Array()
	for i in 6:
		var way := Vector3(cos(i * 2.4), 0, sin(i * 2.4))
		var across := Vector3(-way.z, 0, way.x) * 0.022
		var root := way * 0.05 * (i % 3)
		var tip := way * (0.12 + 0.09 * (i % 3)) + Vector3.UP * (0.65 + 0.35 * fmod(i * 0.62, 1.0))
		points.append_array([root - across, root + across, tip])
	return _triangles(points)


func _blade_mesh(width: float) -> ArrayMesh:
	var points := PackedVector3Array()
	for i in 3:
		var across := Vector3(cos(i * 2.1), 0, sin(i * 2.1)) * width
		var root := Vector3(sin(i * 4.0), 0, cos(i * 4.0)) * width
		points.append_array([root - across, root + across, root * 1.8 + Vector3.UP])
	return _triangles(points)


func _triangles(points: PackedVector3Array) -> ArrayMesh:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh
