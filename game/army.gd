class_name Army
extends Node3D
## Every soldier on the field, in six draw calls: three levels of detail for
## each side. This script runs once per battle step; between steps the graphics
## chip moves and animates everyone by itself (shaders/soldier.gdshader).

enum { FORMING, ADVANCING, THROWING, MELEE, ROUTING, DEAD, UNSEEN, RALLYING }
enum { PILUM, SWORD, EMPTY }  # what a man has in his hand; EMPTY: sword sheathed

const LEGIONARY := preload("res://art/soldiers/legionary.res")
const VIKING := "res://art/soldiers/viking.res"  # only loaded if they fight
const FPS := 30.0
const LEVELS := 3
## Where each level of detail ends, by quality.
const REACH := [[14.0, 45.0], [22.0, 80.0], [35.0, 130.0]]
const SORT_EVERY := 0.2  # seconds between choosing levels of detail
const TEAM := [Color(0.42, 0.045, 0.035), Color(0.05, 0.13, 0.33)]
## How men stand and move, by what's in their hands. A tribesman's weapon never
## leaves his: for him SWORD means raised and EMPTY means lowered.
const MOVES := [
	{"stand": "idle", "walk": "walk", "jog": "jog", "run": "run", "flee": "flee", "winded": "winded"},
	{"stand": "ready", "walk": "advance", "jog": "jog_sword", "run": "charge", "flee": "flee_sword", "winded": "winded_sword"},
	{"stand": "rest", "walk": "stroll", "jog": "jog_bare", "run": "jog_bare", "flee": "flee_bare", "winded": "winded_bare"},
]
const MOVES_AXE := {"stand": "ready", "walk": "advance", "jog": "run", "run": "charge", "flee": "flee", "winded": "winded"}
const MOVES_SPEAR := {"stand": "spear_ready", "walk": "advance", "jog": "run", "run": "spear_charge", "flee": "flee", "winded": "spear_winded"}
const FIGHTING: Array[String] = ["thrust", "plunge", "jab", "thrust", "bash", "ready"]
const FIGHTING_AXE: Array[String] = ["slash", "slash", "slash", "bash", "ready"]
const FIGHTING_SPEAR: Array[String] = ["spear_low", "spear_high", "spear_low", "bash", "spear_ready"]
## Metres a second at which each move's feet don't slide: Romans, then tribesmen.
const PACES := [
	{"walk": 1.4, "jog": 2.5, "run": 2.5, "flee": 4.1}, {"walk": 1.35, "jog": 2.8, "run": 2.8, "flee": 2.8},
]
const ALERT_M := 25.0  # swords are out if an enemy is about this near
const CALM_S := 3.0  # and put away this long after the last one was
const CELL_M := 10.0
## What men wear, four of each to choose from; see soldier.gdshader.
const LOOKS := {
	"red": {
		"cloths": [Color(0.42, 0.045, 0.035), Color(0.36, 0.05, 0.04), Color(0.38, 0.10, 0.06), Color(0.42, 0.34, 0.24)],
		"boards": [Color(0.42, 0.045, 0.035), Color(0.28, 0.035, 0.04), Color(0.36, 0.10, 0.05), Color(0.33, 0.06, 0.09)],
		"trims": [Color(0.78, 0.58, 0.20), Color(0.70, 0.66, 0.54), Color(0.74, 0.55, 0.22), Color(0.60, 0.46, 0.28)],
		"hairs": [Color(0.16, 0.11, 0.07), Color(0.09, 0.075, 0.065), Color(0.26, 0.17, 0.09), Color(0.33, 0.29, 0.25)],
	},
	"blue": {
		"cloths": [Color(0.05, 0.13, 0.33), Color(0.06, 0.15, 0.30), Color(0.14, 0.22, 0.32), Color(0.40, 0.37, 0.31)],
		"boards": [Color(0.05, 0.13, 0.33), Color(0.03, 0.07, 0.20), Color(0.06, 0.23, 0.29), Color(0.16, 0.19, 0.31)],
		"trims": [Color(0.78, 0.58, 0.20), Color(0.70, 0.66, 0.54), Color(0.74, 0.55, 0.22), Color(0.60, 0.46, 0.28)],
		"hairs": [Color(0.16, 0.11, 0.07), Color(0.09, 0.075, 0.065), Color(0.26, 0.17, 0.09), Color(0.33, 0.29, 0.25)],
	},
	"tribal": {
		"cloths": [Color(0.22, 0.26, 0.16), Color(0.33, 0.24, 0.15), Color(0.16, 0.22, 0.29), Color(0.40, 0.34, 0.24)],
		"boards": [Color(0.15, 0.24, 0.32), Color(0.15, 0.14, 0.12), Color(0.24, 0.29, 0.15), Color(0.42, 0.35, 0.22)],
		"trims": [Color(0.55, 0.50, 0.38), Color(0.55, 0.50, 0.38), Color(0.10, 0.09, 0.08), Color(0.50, 0.38, 0.14)],
		"hairs": [Color(0.42, 0.20, 0.08), Color(0.52, 0.38, 0.17), Color(0.22, 0.14, 0.08), Color(0.38, 0.35, 0.31)],
	},
}
## Played to the end, then something else is chosen. The rest loop.
const ONCE: Array[String] = ["fall", "throw", "stagger", "thrust", "plunge", "jab", "slash", "bash", "spear_high", "spear_low"]
const PER_MAN := 16  # numbers in a MultiMesh buffer: 12 "transform", 4 custom

var clock_scale := 1.0  # how fast legs and swords move

var _field: Field
var _reach: Array = []
var _sides := PackedInt32Array()
var _models: Array[SoldierModel] = [LEGIONARY, LEGIONARY]
var _state := PackedInt32Array()
var _clip: Array[String] = []
var _hands := PackedByteArray()  # PILUM, SWORD or EMPTY
var _calm := PackedFloat32Array()  # seconds since an enemy was near
var _spears := PackedByteArray()  # 1: a tribesman with a spear, not an axe
var _tribal: Array[bool] = [false, false]
var _luck := PackedFloat32Array()
var _men := PackedFloat32Array()  # PER_MAN numbers each, as the shader wants them
var _paints: Array[ShaderMaterial] = []
var _groups: Array[MultiMesh] = []  # LEVELS for side 0, then for side 1
var _share := 1.0
var _elapsed := 0.0
var _since_sort := 0.0


func build(welcome: Dictionary, field: Field, quality: int) -> void:
	_field = field
	_reach = REACH[quality]
	_sides = PackedInt32Array(welcome.sides)
	var centuries: Array = welcome.get("centuries", [])
	for side in 2:
		_tribal[side] = welcome.get("factions", ["", ""])[side] == "tribal_warband"
		_models[side] = load(VIKING) if _tribal[side] else LEGIONARY
	var count := _sides.size()
	_state.resize(count)
	_state.fill(-1)
	_clip.resize(count)
	_clip.fill("")
	_hands.resize(count)
	_calm.resize(count)
	_calm.fill(CALM_S * 2)
	_spears.resize(count)
	_luck.resize(count)
	_men.resize(count * PER_MAN)
	var last := -1
	var place := 0  # in his Century
	for i in count:
		_luck[i] = randf()
		_men[i * PER_MAN + 12] = _luck[i]
		var century: int = centuries[i] if centuries else 0
		if century != last:
			last = century
			place = 0
		var kind := _tribesman(place) if _tribal[_sides[i]] else _roman(place)
		_men[i * PER_MAN + 14] = kind + (century % 4) * 128
		if _tribal[_sides[i]]:
			_hands[i] = EMPTY
			_spears[i] = 1 if kind & wears([SoldierModel.Part.SPEAR]) else 0
		place += 1
	for side in 2:
		var model := _models[side]
		var paint := paint_for(model, "tribal" if _tribal[side] else "blue" if side else "red")
		_paints.append(paint)
		var shade := ShaderMaterial.new()
		shade.shader = preload("res://shaders/shade.gdshader")
		shade.render_priority = -1  # under the blood
		shade.set_shader_parameter("fall_row", float(model.clips.fall[0]))
		shade.set_shader_parameter("cast", quality == 0)
		field.show_lie(shade)
		_paints.append(shade)
		for level in LEVELS:
			var group := MultiMesh.new()
			group.transform_format = MultiMesh.TRANSFORM_3D
			group.use_custom_data = true
			group.mesh = _with_shade(model.meshes[level], paint, shade)
			group.instance_count = _sides.count(side)
			group.visible_instance_count = 0
			var shown := MultiMeshInstance3D.new()
			shown.multimesh = group
			shown.custom_aabb = AABB(Vector3(-900, -20, -900), Vector3(1800, 100, 1800))
			add_child(shown)
			_groups.append(group)


## The soldier plus a flat square for the dark patch under him.
func _with_shade(man: ArrayMesh, paint: Material, shade: Material) -> ArrayMesh:
	var both: ArrayMesh = man.duplicate()
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([
		Vector3(-1, 0, -1), Vector3(1, 0, -1), Vector3(1, 0, 1), Vector3(-1, 0, 1)
	])
	arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 1, 2, 0, 2, 3])
	both.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	for i in both.get_surface_count() - 1:
		both.surface_set_material(i, paint)
	both.surface_set_material(both.get_surface_count() - 1, shade)
	return both


static func paint_for(model: SoldierModel, look: String) -> ShaderMaterial:
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/soldier.gdshader")
	paint.set_shader_parameter("poses", ImageTexture.create_from_image(model.poses))
	paint.set_shader_parameter("skin", ImageTexture.create_from_image(model.skin))
	paint.set_shader_parameter("tribal", look == "tribal")
	for part: String in LOOKS[look]:
		paint.set_shader_parameter(part, PackedColorArray(LOOKS[look][part]))
	return paint


static func wears(parts: Array) -> int:
	var kind := 0
	for part: int in parts:
		kind |= 1 << (part - 1)
	return kind


## `place`: his number in the Century. The first stands at the front corner.
static func _roman(place: int) -> int:
	const Part := SoldierModel.Part
	if place == 0:
		return wears([Part.HELMET, Part.CREST_WIDE, Part.CLOAK])  # the centurion
	if place == 1:
		return wears([Part.HELMET, Part.CREST_LONG])  # his optio
	var luck := randf()
	if luck < 0.08:
		return 0  # bare-headed
	return wears([Part.HELMET, Part.CREST_LONG]) if luck < 0.12 else wears([Part.HELMET])


static func _tribesman(_place: int) -> int:
	const Part := SoldierModel.Part
	var parts := [Part.SPEAR if randf() < 0.5 else Part.AXE]
	if randf() < 0.6:
		parts.append(Part.HELMET)
	if randf() < 0.55:
		parts.append(Part.FUR)
	return wears(parts)


func share_of_step() -> float:
	return _share


func side_of(i: int) -> int:
	return _sides[i]


## Where a man is drawn right now.
func position_of(i: int) -> Vector3:
	var at := i * PER_MAN
	return Vector3(_men[at], _men[at + 1], _men[at + 2]).lerp(
		Vector3(_men[at + 4], _men[at + 5], _men[at + 6]), _share
	)


## Where he'll be at the end of this step.
func goal_of(i: int) -> Vector3:
	var at := i * PER_MAN
	return Vector3(_men[at + 4], _men[at + 5], _men[at + 6])


## A new second of battle: four floats per man (x, y, state, facing).
func step(table: PackedFloat32Array, seconds: float) -> void:
	_look_out(table, seconds)
	for i in _sides.size():
		var state := int(table[i * 4 + 2])
		var was := _state[i]
		var at := i * PER_MAN
		_men[at + 15] = 0.0
		if state == UNSEEN:  # he's left where he was last seen, but not drawn
			if was != UNSEEN:
				for k in 4:
					_men[at + k] = _men[at + 4 + k]
			_state[i] = UNSEEN
			continue
		var is_new := was < 0 or was == UNSEEN
		if state == DEAD and was == DEAD:
			_men[at + 10] += _elapsed * _men[at + 11]
			for k in 4:  # the dead stay where they fell: his last step is over
				_men[at + k] = _men[at + 4 + k]
			continue
		var goal := _field.at(table[i * 4], table[i * 4 + 1])
		var turn := table[i * 4 + 3] + PI
		if state == DEAD:
			turn += (_luck[i] - 0.5) * 1.2  # nobody falls quite straight
		if is_new:
			_clip[i] = ""  # nothing to blend from
			_men[at + 4] = goal.x
			_men[at + 5] = goal.y
			_men[at + 6] = goal.z
			_men[at + 7] = turn
		var dx := goal.x - _men[at + 4]
		var dz := goal.z - _men[at + 6]
		var faced := _men[at + 7]
		_men[at] = _men[at + 4]
		_men[at + 1] = _men[at + 5]
		_men[at + 2] = _men[at + 6]
		_men[at + 3] = faced
		_men[at + 4] = goal.x
		_men[at + 5] = goal.y
		_men[at + 6] = goal.z
		_men[at + 7] = faced + angle_difference(faced, turn)
		_men[at + 10] += _elapsed * _men[at + 11]
		_state[i] = state
		_choose_clip(i, was, sqrt(dx * dx + dz * dz) / seconds)
		if state == DEAD and is_new:  # he fell while nobody was looking
			_men[at + 10] = absf(_men[at + 9])
	_elapsed = 0.0
	_since_sort = SORT_EVERY


## Who has an enemy near? Asked of squares of ground rather than man by man, so
## thousands cost no more than the ground they stand on.
func _look_out(table: PackedFloat32Array, seconds: float) -> void:
	var held: Array[Dictionary] = [{}, {}]  # squares with someone to fear in them
	var squares: Array[Vector2i] = []
	squares.resize(_sides.size())
	for i in _sides.size():
		var state := int(table[i * 4 + 2])
		if state == DEAD or state == UNSEEN:
			continue
		var square := Vector2i(floori(table[i * 4] / CELL_M), floori(table[i * 4 + 1] / CELL_M))
		squares[i] = square
		if state != ROUTING:
			held[_sides[i]][square] = true
	# The squares each side should worry about: all those round an enemy's.
	var near: Array[Dictionary] = [{}, {}]
	var far := int(ALERT_M / CELL_M)
	for side in 2:
		for square: Vector2i in held[1 - side]:
			for x in range(-far, far + 1):
				for y in range(-far, far + 1):
					if x * x + y * y <= far * far + 1:
						near[side][square + Vector2i(x, y)] = true
	for i in _sides.size():
		var state := int(table[i * 4 + 2])
		if state == DEAD or state == UNSEEN:
			continue
		if state == THROWING or state == MELEE:
			_calm[i] = 0.0
			_hands[i] = SWORD
			continue
		if near[_sides[i]].has(squares[i]):
			_calm[i] = 0.0
		elif state != ROUTING:
			_calm[i] += seconds
		# Nobody stops running to put his sword away, or to draw it.
		if _hands[i] != PILUM and state != ROUTING:
			_hands[i] = SWORD if _calm[i] < CALM_S * (1.0 + _luck[i]) else EMPTY


## The clip for "stand", "walk" and so on, with what he has in his hands.
func _move(i: int, move: String) -> String:
	if not _tribal[_sides[i]]:
		return MOVES[_hands[i]][move]
	if _hands[i] == EMPTY and move in ["stand", "walk"]:
		return "idle" if move == "stand" else "walk"
	return (MOVES_SPEAR if _spears[i] else MOVES_AXE)[move]


func _choose_clip(i: int, was: int, speed: float) -> void:
	var clip := _clip[i]
	var luck := _luck[i]
	var at := i * PER_MAN
	var pace := 1.0
	var finished := _men[at + 10] >= absf(_men[at + 9]) - 1.0
	var move := ""
	match _state[i]:
		DEAD:
			clip = "fall"
			pace = 1.0 + 0.5 * luck
		ROUTING:
			move = "flee" if speed > 2.6 else "jog"
		THROWING:
			clip = "throw"
		MELEE:
			if was != MELEE or (finished if clip in ONCE else randf() < 0.3):
				var blows := FIGHTING
				if _tribal[_sides[i]]:
					blows = FIGHTING_SPEAR if _spears[i] else FIGHTING_AXE
				clip = blows.pick_random()
				if clip == _clip[i] and clip in ONCE:
					_play(i, clip)  # the same swing again, from the top
			pace = 0.65 + 0.35 * luck
		_:
			if clip in ONCE and not finished and speed < 1.5:
				pass
			elif speed > 2.6:
				move = "run"
			elif speed > 1.9:
				move = "jog"
			elif speed > 0.25:
				move = "walk"
			elif _state[i] == RALLYING:
				move = "winded"
				pace = 0.85 + 0.3 * luck
			else:
				move = "stand"
	if move:
		clip = _move(i, move)
		var suits: float = PACES[int(_tribal[_sides[i]])].get(move, 0.0)
		if suits:
			pace = clampf(speed / suits, 0.7 if _state[i] == ROUTING else 0.5, 1.8)
	_men[at + 11] = pace * FPS * clock_scale
	if clip != _clip[i]:
		_play(i, clip)


func _play(i: int, clip: String) -> void:
	var at := i * PER_MAN
	if _clip[i]:  # blend from the pose he's in
		var count := absf(_men[at + 9])
		var frame := _men[at + 10]
		frame = minf(frame, count - 1.0) if _men[at + 9] < 0 else fmod(frame, count)
		_men[at + 15] = _men[at + 8] + floorf(frame) + 1.0
	_clip[i] = clip
	var row: Array = _models[_sides[i]].clips[clip]
	var once := clip in ONCE
	_men[at + 8] = row[0]
	_men[at + 9] = -row[1] if once else row[1]
	_men[at + 10] = 0.0 if once else _luck[i] * row[1]


## He's been hit, or is covered in someone else's blood.
func bleed(i: int, amount: float, stagger := false) -> void:
	var at := i * PER_MAN + 13
	var most := 0.55 if _state[i] == DEAD else 0.42
	_men[at] = minf(most * (0.7 + 0.3 * _luck[i]), _men[at] + amount)
	if stagger and _state[i] == MELEE:
		_play(i, "stagger")


func cheer(side: int) -> void:
	for i in _sides.size():
		if _sides[i] == side and _state[i] not in [DEAD, ROUTING, UNSEEN]:
			_play(i, "cheer")
			_men[i * PER_MAN + 11] = FPS * (0.7 + 0.5 * _luck[i])
	_since_sort = SORT_EVERY


## `share`: how far between the last two steps we are, 0 to 1.
func show_at(share: float, delta: float, eye: Vector3) -> void:
	_share = share
	_elapsed += delta
	_since_sort += delta
	if _since_sort >= SORT_EVERY:
		_since_sort = 0.0
		_sort(eye)
	for paint in _paints:
		paint.set_shader_parameter("share", share)
		paint.set_shader_parameter("elapsed", _elapsed)


func _sort(eye: Vector3) -> void:
	var buffers: Array[PackedFloat32Array] = []
	for group in _groups:
		buffers.append(PackedFloat32Array())
	var near: float = _reach[0] * _reach[0]
	var middle: float = _reach[1] * _reach[1]
	for i in _sides.size():
		if _state[i] == UNSEEN:
			continue
		var at := i * PER_MAN
		var gap := eye.distance_squared_to(Vector3(_men[at + 4], _men[at + 5], _men[at + 6]))
		var level := 0 if gap < near else 1 if gap < middle else 2
		buffers[_sides[i] * LEVELS + level].append_array(_men.slice(at, at + PER_MAN))
	for i in _groups.size():
		var group := _groups[i]
		group.visible_instance_count = buffers[i].size() / PER_MAN
		buffers[i].resize(group.instance_count * PER_MAN)
		group.buffer = buffers[i]
