class_name Effects
extends Node3D
## Javelins, blood, order arrows, standards and messengers.

const LIFE_S := 0.4  # a javelin's
const ARROW_SPEED := 42.0  # metres a second
const SHOWN_HITS := 0.35  # share of ordinary blows that draw blood you can see
const MOST := 900  # javelins in the air
const MOST_SPRAYS := 700
const MOST_STAINS := 6000
const MOST_STUCK := 1500
const DROPS := 26  # in one spray
const ARROWS := {"attack": Color(0.95, 0.22, 0.12), "retreat": Color(0.92, 0.92, 0.86), "pursue": Color(1.0, 0.45, 0.10)}
const COMMANDER := "commander"  # his key among the runners
const COMMANDER_SPEED := 9.0  # metres a second: his place jumps when a century is lost
const TOO_NEAR := 5.0  # metres: a messenger beside the General would fill the view
const MOVING := Color(1.0, 0.80, 0.28)

var show_arrows := true

var _field: Field
var _army: Army
var _flying: Array[Array] = []  # [from, to, age, whether it's an arrow]
var _javelins: MultiMesh
var _stuck: MultiMesh  # javelins in the ground
var _shafts: MultiMesh  # arrows, in the air and in the ground
var _stuck_shafts: MultiMesh
var _sprays: MultiMesh
var _stains: MultiMesh
var _used := {}  # MultiMesh -> how many ever placed; the oldest are reused
var _wet: Array[ShaderMaterial] = []  # paints that need to know the time
var _clock := 0.0
var _arrows: Array[MeshInstance3D] = []
var _standards: Array[Node3D] = []
var _runners := {}  # wing + direction -> Horse
var _routes := {}  # the same -> [where he was, where he's going, metres a second]
var _colors := {}
var _commander_color: Color
var _step_seconds := 1.0
var _horses := 0  # so their coats take turns


func build(field: Field, army: Army, welcome: Dictionary, colors: Dictionary) -> void:
	_field = field
	_army = army
	_colors = colors
	_step_seconds = welcome.seconds_per_step
	if welcome.get("commander"):
		_commander_color = colors[welcome.commander.wing]
	var shaft := CylinderMesh.new()
	shaft.top_radius = 0.012
	shaft.bottom_radius = 0.02
	shaft.height = 2.0
	shaft.radial_segments = 5
	var wood := _wood(Color(0.22, 0.15, 0.09))
	_javelins = _many(shaft, wood, MOST, false)
	_stuck = _many(shaft, wood, MOST_STUCK, false)
	_shafts = _many(_arrow_mesh(), wood, MOST, false)
	_stuck_shafts = _many(_arrow_mesh(), wood, MOST_STUCK, false)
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
	var own := _standard(Army.TEAM[0], 11.0)
	own.position = field.at(welcome.headquarters[0] - 3.0, welcome.headquarters[1] + 5.0)  # clear of the General


## A thin shaft with two crossed feathers, longer than life or it wouldn't show.
func _arrow_mesh() -> ArrayMesh:
	var shaft := CylinderMesh.new()
	shaft.top_radius = 0.006
	shaft.bottom_radius = 0.006
	shaft.height = 0.85
	shaft.radial_segments = 4
	shaft.rings = 0
	var tool := SurfaceTool.new()
	tool.append_from(shaft, 0, Transform3D.IDENTITY)
	var feather := QuadMesh.new()
	feather.size = Vector2(0.032, 0.11)
	for turn: float in [0.0, PI / 2]:
		for side: float in [0.0, PI]:  # seen from both sides
			tool.append_from(feather, 0, Transform3D(Basis(Vector3.UP, turn + side), Vector3(0, -0.35, 0)))
	return tool.commit()


func _wet_paint(shader: Shader) -> ShaderMaterial:
	var paint := ShaderMaterial.new()
	paint.shader = shader
	_wet.append(paint)
	return paint


func _wood(color: Color) -> ShaderMaterial:
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/plain.gdshader")
	paint.set_shader_parameter("tint", color)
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
	pole.mesh = stick
	pole.material_override = _wood(Color(0.72, 0.55, 0.25))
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
				var by := int(event[0])
				_flying.append([by, int(event[1]), -_army.shoot(by, delay), _army.is_archer(by)])
		elif int(event[2]) == 1 or randf() < SHOWN_HITS:
			_wound(int(event[0]), int(event[1]), int(event[2]) == 1, delay)
	_send_runners(message.riders, message.get("commander"), seconds_shown)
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
	var neck := spot + Vector3.UP * (randf_range(1.0, 1.5) + _army.raised(whom)) - away * 0.15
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


func show_at(message: Dictionary, delta: float, eye: Vector3) -> void:
	_clock += delta
	for paint in _wet:
		paint.set_shader_parameter("now", _clock)
	_show_flying(delta)
	var units: Array = message.posts + message.enemies
	while _standards.size() < units.size():  # the enemy's, once we know how many he has
		_standards.append(_standard(Army.TEAM[1], 7.5))
	for i in _standards.size():
		_standards[i].visible = i < units.size() and units[i].men > 0 and units[i].get("seen", true)
		if not _standards[i].visible:
			continue
		# Glide: the middle of a fighting unit can jump as men fall.
		var spot := _field.at(units[i].x, units[i].y)
		var far := _standards[i].position.distance_to(spot) > 40.0
		_standards[i].position = spot if far else _standards[i].position.lerp(spot, minf(1.0, delta * 4))
	_show_runners(delta, eye)


func _show_flying(delta: float) -> void:
	var kept: Array[Array] = []
	var shown := 0
	var shafts := 0
	for item in _flying:
		item[2] += delta
		var start := _army.position_of(item[0]) + Vector3.UP * (1.6 if item[3] else 1.9 + _army.raised(item[0]))
		var end := _army.position_of(item[1]) + Vector3.UP * (0.7 + _army.raised(item[1]))
		var far := start.distance_to(end)
		var share: float = item[2] / (maxf(0.2, far / ARROW_SPEED) if item[3] else LIFE_S)
		if share >= 1.0:  # it stays where it landed
			var miss := Vector3(randf() - 0.5, 0, randf() - 0.5) * 1.6
			var lean := ((end - start).normalized() * 0.8 + Vector3.DOWN + miss * 0.3).normalized()
			var spot := end + miss
			spot.y = _field.height(-spot.z, -spot.x) + (0.28 if item[3] else 0.75)
			_put(_stuck_shafts if item[3] else _stuck, Transform3D(Basis(Quaternion(Vector3.UP, lean)), spot))
			continue
		kept.append(item)
		if share < 0.0:
			continue
		var arc := Vector3.UP * far * (0.10 if item[3] else 0.16)
		var ahead := (end - start + arc * PI * cos(share * PI)).normalized()
		var spot := start.lerp(end, share) + arc * sin(share * PI)
		var placed := Transform3D(Basis(Quaternion(Vector3.UP, ahead)), spot)
		if item[3]:
			_shafts.set_instance_transform(shafts, placed)
			shafts += 1
		else:
			_javelins.set_instance_transform(shown, placed)
			shown += 1
	_flying = kept
	_javelins.visible_instance_count = shown
	_shafts.visible_instance_count = shafts


## A dashed ribbon over the ground to wherever this wing has been told to go.
func _draw_arrow(arrow: MeshInstance3D, post: Dictionary) -> void:
	arrow.visible = false
	if not show_arrows or post.target == null or post.men == 0:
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


## A new second of battle: where each messenger, and the officers' commander, rides next.
func _send_runners(riders: Array, commander: Variant, seconds_shown: float) -> void:
	var seen := {}
	if commander != null:
		seen[COMMANDER] = true
		var place := Vector2(commander[0], commander[1])
		if not _runners.has(COMMANDER):
			_runners[COMMANDER] = _runner(_commander_color, true)
			_routes[COMMANDER] = [place, place, 0.0]
			_runners[COMMANDER].stand(_field, place, 0.0)
		var at: Vector2 = _routes[COMMANDER][1]
		var next := at.move_toward(place, COMMANDER_SPEED * _step_seconds)
		_routes[COMMANDER] = [at, next, at.distance_to(next) / seconds_shown]
	for rider: Dictionary in riders:
		var key: String = "%s %s %s" % [rider.wing, rider.outbound, rider.left]
		seen[key] = true
		var spot := Vector2(rider.x, rider.y)
		if not _runners.has(key):
			_runners[key] = _runner(_colors.get(rider.wing, Hud.GOLD))
			_routes[key] = [spot, spot, 0.0]
			_runners[key].stand(_field, spot, 0.0 if rider.outbound else PI)
		var from: Vector2 = _routes[key][1]
		if from.distance_to(spot) > 80.0:  # he has only just come back into sight
			from = spot
		_routes[key] = [from, spot, from.distance_to(spot) / seconds_shown]
	for key: String in _runners.keys():
		if not seen.has(key):
			_runners[key].queue_free()
			_runners.erase(key)
			_routes.erase(key)


func _show_runners(delta: float, eye: Vector3) -> void:
	for key: String in _runners:
		var horse: Horse = _runners[key]
		var route: Array = _routes[key]
		var way: Vector2 = route[1] - route[0]
		var heading := horse.rotation.y - PI
		if way.length() > 0.3:
			heading = lerp_angle(heading, way.angle(), minf(1.0, delta * 6.0))
		horse.stand(_field, route[0].lerp(route[1], _army.share_of_step()), heading)
		horse.show_at(route[2], delta, eye)
		horse.visible = horse.position.distance_to(eye) > TOO_NEAR


## {"spot": where he is in the battle}, or empty if he isn't shown.
func commander() -> Dictionary:
	if not _runners.has(COMMANDER):
		return {}
	var at: Vector3 = _runners[COMMANDER].position
	return {"spot": Vector2(-at.z, -at.x)}


func _runner(color: Color, commands := false) -> Horse:
	_horses += 1
	var horse := Horse.new(_horses, color.darkened(0.55))
	const Part := SoldierModel.Part
	horse.carry(Army.wears([Part.HELMET, Part.CREST_WIDE, Part.CLOAK] if commands else [Part.HELMET]))
	add_child(horse)
	var flag := _standard(color, 4.6)
	flag.reparent(horse, false)
	flag.position = Vector3(-0.30, 1.25, -0.25)
	flag.scale = Vector3.ONE * 0.55
	return horse
