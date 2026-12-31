class_name Effects
extends Node3D
## Javelins, blood, order arrows, standards and messengers.

const LIFE_S := 0.4
const SHOWN_HITS := 0.35  # share of ordinary blows that draw blood you can see
const MOST := 900  # javelins in the air
const MOST_SPRAYS := 700
const MOST_STAINS := 6000
const MOST_STUCK := 1500
const DROPS := 26  # in one spray
const ARROWS := {"attack": Color(0.95, 0.22, 0.12), "retreat": Color(0.92, 0.92, 0.86)}
const MOVING := Color(1.0, 0.80, 0.28)

var _field: Field
var _army: Army
var _flying: Array[Array] = []  # javelins: [from, to, age]
var _javelins: MultiMesh
var _stuck: MultiMesh  # javelins in the ground
var _sprays: MultiMesh
var _stains: MultiMesh
var _used := {}  # MultiMesh -> how many ever placed; the oldest are reused
var _wet: Array[ShaderMaterial] = []  # paints that need to know the time
var _clock := 0.0
var _arrows: Array[MeshInstance3D] = []
var _standards: Array[Node3D] = []
var _runners := {}  # wing + direction -> Node3D
var _colors := {}
var _home := Vector3.ZERO


func build(field: Field, army: Army, welcome: Dictionary, colors: Dictionary) -> void:
	_field = field
	_army = army
	_colors = colors
	var shaft := CylinderMesh.new()
	shaft.top_radius = 0.012
	shaft.bottom_radius = 0.02
	shaft.height = 2.0
	shaft.radial_segments = 5
	var wood := StandardMaterial3D.new()
	wood.albedo_color = Color(0.22, 0.15, 0.09)
	_javelins = _many(shaft, wood, MOST, false)
	_stuck = _many(shaft, wood, MOST_STUCK, false)
	_sprays = _many(_drops(), _wet_paint(preload("res://shaders/spray.gdshader")), MOST_SPRAYS, true)
	var flat := PlaneMesh.new()
	flat.size = Vector2.ONE
	_stains = _many(flat, _wet_paint(preload("res://shaders/stain.gdshader")), MOST_STAINS, true)
	for officer: Dictionary in welcome.officers:
		_standards.append(_standard(colors[officer.wing], 7.5))
		var arrow := MeshInstance3D.new()
		var paint := ShaderMaterial.new()
		paint.shader = preload("res://shaders/arrow.gdshader")
		arrow.material_override = paint
		arrow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(arrow)
		_arrows.append(arrow)
	for i in 3:
		_standards.append(_standard(Army.TEAM[1], 7.5))
	var own := _standard(Army.TEAM[0], 11.0)
	_home = field.at(welcome.headquarters[0], welcome.headquarters[1])
	own.position = _home


func _wet_paint(shader: Shader) -> ShaderMaterial:
	var paint := ShaderMaterial.new()
	paint.shader = shader
	_wet.append(paint)
	return paint


func _many(mesh: Mesh, paint: Material, most: int, custom: bool) -> MultiMesh:
	var many := MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.use_custom_data = custom
	many.mesh = mesh
	many.instance_count = most
	many.visible_instance_count = 0
	var shown := MultiMeshInstance3D.new()
	shown.multimesh = many
	shown.material_override = paint
	shown.custom_aabb = AABB(Vector3(-900, -20, -900), Vector3(1800, 100, 1800))
	shown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(shown)
	_used[many] = 0
	return many


## The next free place in a group, or its oldest one once it's full.
func _put(many: MultiMesh, where: Transform3D, custom := Color.BLACK) -> void:
	var at: int = _used[many] % many.instance_count
	_used[many] += 1
	many.visible_instance_count = mini(_used[many], many.instance_count)
	many.set_instance_transform(at, where)
	if many.use_custom_data:
		many.set_instance_custom_data(at, custom)


## A mesh of loose quads; the shader throws them.
func _drops() -> ArrayMesh:
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in DROPS:
		var way := Vector2(randf(), randf())
		var luck := Color(randf(), randf(), 0.9 if i < 3 else randf() * 0.6)
		for corner: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(1, 1), Vector2(0, 0), Vector2(1, 1), Vector2(0, 1)]:
			tool.set_uv(corner)
			tool.set_uv2(way)
			tool.set_color(luck)
			tool.add_vertex(Vector3.ZERO)
	return tool.commit()


func _standard(color: Color, tall: float) -> Node3D:
	var whole := Node3D.new()
	var pole := MeshInstance3D.new()
	var stick := CylinderMesh.new()
	stick.top_radius = 0.04
	stick.bottom_radius = 0.05
	stick.height = tall
	var wood := StandardMaterial3D.new()
	wood.albedo_color = Color(0.72, 0.55, 0.25)
	pole.mesh = stick
	pole.material_override = wood
	pole.position.y = tall / 2
	whole.add_child(pole)
	var cloth := MeshInstance3D.new()
	var sheet := PlaneMesh.new()
	sheet.orientation = PlaneMesh.FACE_Z
	sheet.size = Vector2(3.6, 2.4)
	sheet.subdivide_width = 12
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/flag.gdshader")
	paint.set_shader_parameter("tint", color)
	cloth.mesh = sheet
	cloth.material_override = paint
	cloth.position = Vector3(1.8, tall - 1.3, 0)
	whole.add_child(cloth)
	add_child(whole)
	return whole


func step(message: Dictionary, seconds_shown: float) -> void:
	for event: Array in message.events:
		# Spread over the step, or every blow would land at the same moment.
		var delay := randf() * seconds_shown
		if int(event[2]) == 2:
			if _flying.size() < MOST:
				_flying.append([int(event[0]), int(event[1]), -delay])
		elif int(event[2]) == 1 or randf() < SHOWN_HITS:
			_wound(int(event[0]), int(event[1]), int(event[2]) == 1, delay)
	for i in message.posts.size():
		_draw_arrow(_arrows[i], message.posts[i])


func _wound(by: int, whom: int, kills: bool, delay: float) -> void:
	var from := _army.goal_of(by)
	var spot := _army.goal_of(whom)
	var away := spot - from
	away.y = 0.0
	away = away.normalized() if away.length() > 0.05 else Vector3.FORWARD
	_army.bleed(whom, 0.40 if kills else 0.12, not kills and randf() < 0.4)
	_army.bleed(by, 0.10 if kills else 0.02)
	var neck := spot + Vector3.UP * randf_range(1.0, 1.5) - away * 0.15
	var start := _clock + delay
	_put(_sprays, Transform3D(Basis.looking_at(away), neck), Color(start, 1.0 if kills else 0.4, 0))
	_stain(spot + away * randf_range(0.2, 0.9), randf_range(0.4, 1.0), start + 0.4, 0.0)
	if kills:
		_stain(spot + away * 0.3, randf_range(1.3, 2.5), start + 0.8, 1.0)


func _stain(spot: Vector3, size: float, start: float, slow: float) -> void:
	spot += Vector3(randf() - 0.5, 0, randf() - 0.5) * 0.5
	spot.y = _field.height(-spot.z, -spot.x) + 0.05 + randf() * 0.03
	var turned := Basis(Vector3.UP, randf() * TAU).scaled(Vector3.ONE * size)
	_put(_stains, Transform3D(turned, spot), Color(start, randf(), slow))


func show_at(message: Dictionary, now: float, delta: float, eye: Vector3) -> void:
	_clock += delta
	for paint in _wet:
		paint.set_shader_parameter("now", _clock)
	_show_flying(delta)
	var units: Array = message.posts + message.enemies
	for i in units.size():
		_standards[i].visible = units[i].men > 0
		# Glide: the middle of a fighting unit can jump as men fall.
		var spot := _field.at(units[i].x, units[i].y)
		var far := _standards[i].position.distance_to(spot) > 40.0
		_standards[i].position = spot if far else _standards[i].position.lerp(spot, minf(1.0, delta * 4))
	_show_runners(message, now)


func _show_flying(delta: float) -> void:
	var kept: Array[Array] = []
	var shown := 0
	for item in _flying:
		item[2] += delta
		var share: float = item[2] / LIFE_S
		var start := _army.position_of(item[0]) + Vector3.UP * 1.9
		var end := _army.position_of(item[1]) + Vector3.UP * 0.7
		if share >= 1.0:  # it stays where it landed
			var miss := Vector3(randf() - 0.5, 0, randf() - 0.5) * 1.6
			var lean := ((end - start).normalized() * 0.8 + Vector3.DOWN + miss * 0.3).normalized()
			_put(_stuck, Transform3D(Basis(Quaternion(Vector3.UP, lean)), end + miss + Vector3.UP * 0.05))
			continue
		kept.append(item)
		if share < 0.0:
			continue
		var arc := Vector3.UP * start.distance_to(end) * 0.16
		var ahead := (end - start + arc * PI * cos(share * PI)).normalized()
		var spot := start.lerp(end, share) + arc * sin(share * PI)
		_javelins.set_instance_transform(shown, Transform3D(Basis(Quaternion(Vector3.UP, ahead)), spot))
		shown += 1
	_flying = kept
	_javelins.visible_instance_count = shown


## A dashed ribbon over the ground to wherever this wing has been told to go.
func _draw_arrow(arrow: MeshInstance3D, post: Dictionary) -> void:
	arrow.visible = false
	if post.target == null or post.men == 0:
		return
	var start := Vector2(post.x, post.y)
	var end := Vector2(post.target[0], post.target[1])
	var length := start.distance_to(end)
	if length < 16.0:
		return
	arrow.visible = true
	var ahead := (end - start) / length
	var aside := Vector2(-ahead.y, ahead.x)
	var ribbon := SurfaceTool.new()
	ribbon.begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var pieces := int(length / 3.0)
	for i in pieces + 1:
		var along := lerpf(8.0, length - 5.0, float(i) / pieces)
		for side: float in [-1.0, 1.0]:
			var spot := start + ahead * along + aside * side * 0.8
			ribbon.set_uv(Vector2(along, 0))
			ribbon.add_vertex(_field.at(spot.x, spot.y, 0.5))
	var mesh := ribbon.commit()
	var head := SurfaceTool.new()
	head.begin(Mesh.PRIMITIVE_TRIANGLES)
	for corner: Vector2 in [end, end - ahead * 6 + aside * 3, end - ahead * 6 - aside * 3]:
		head.set_uv(Vector2(-1, 0))
		head.add_vertex(_field.at(corner.x, corner.y, 0.55))
	arrow.mesh = head.commit(mesh)
	arrow.material_override.set_shader_parameter("tint", ARROWS.get(post.action, MOVING))


func _show_runners(message: Dictionary, now: float) -> void:
	var seen := {}
	for rider: Dictionary in message.riders:
		var key: String = "%s %s %s" % [rider.wing, rider.outbound, rider.left]
		seen[key] = true
		if not _runners.has(key):
			_runners[key] = _runner(_colors[rider.wing])
		var runner: Node3D = _runners[key]
		var wing: int = _colors.keys().find(rider.wing)
		var there := _standards[wing].position
		var start := _home if rider.outbound else there
		var end := there if rider.outbound else _home
		var share := clampf((now - rider.left) / maxf(rider.arrives - rider.left, 0.01), 0, 1)
		var spot := start.lerp(end, share)
		runner.position = _field.at(-spot.z, -spot.x)
		var ahead := end - start
		runner.rotation.y = atan2(ahead.x, ahead.z)
	for key: String in _runners.keys():
		if not seen.has(key):
			_runners[key].queue_free()
			_runners.erase(key)


func _runner(color: Color) -> Node3D:
	var whole := Node3D.new()
	whole.add_child(_army.lone_runner())
	var flag := _standard(color, 4.6)
	flag.reparent(whole, false)
	flag.position = Vector3(0, 0.6, -0.3)
	flag.scale = Vector3.ONE * 0.6
	add_child(whole)
	return whole
