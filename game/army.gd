class_name Army
extends Node3D
## Every soldier on the field, in six draw calls: three levels of detail for
## each side. This script runs once per battle step; between steps the graphics
## chip moves and animates everyone by itself (shaders/soldier.gdshader).

enum { FORMING, ADVANCING, THROWING, MELEE, ROUTING, DEAD }

const MODEL := preload("res://art/soldiers/legionary.res")
const FPS := 30.0
const LEVELS := 3
## Where each level of detail ends, by quality.
const REACH := [[14.0, 45.0], [22.0, 80.0], [35.0, 130.0]]
const SORT_EVERY := 0.2  # seconds between choosing levels of detail
const TEAM := [Color(0.42, 0.045, 0.035), Color(0.05, 0.13, 0.33)]
const FIGHTING: Array[String] = ["slash", "backhand", "hack", "bash", "slash", "ready"]
## Played to the end, then something else is chosen. The rest loop.
const ONCE: Array[String] = ["fall", "throw", "stagger", "slash", "backhand", "hack", "bash"]
const PER_MAN := 16  # numbers in a MultiMesh buffer: 12 "transform", 4 custom

var clock_scale := 1.0  # how fast legs and swords move

var _field: Field
var _reach: Array = []
var _sides := PackedInt32Array()
var _state := PackedInt32Array()
var _clip: Array[String] = []
var _drawn := PackedByteArray()  # has thrown his javelin or drawn his sword
var _luck := PackedFloat32Array()
var _men := PackedFloat32Array()  # PER_MAN numbers each, as the shader wants them
var _paints: Array[ShaderMaterial] = []
var _groups: Array[MultiMesh] = []  # LEVELS for side 0, then for side 1
var _share := 1.0
var _elapsed := 0.0
var _since_sort := 0.0


func build(sides: Array, field: Field, quality: int) -> void:
	_field = field
	_reach = REACH[quality]
	_sides = PackedInt32Array(sides)
	var count := _sides.size()
	_state.resize(count)
	_state.fill(-1)
	_clip.resize(count)
	_clip.fill("")
	_drawn.resize(count)
	_luck.resize(count)
	_men.resize(count * PER_MAN)
	for i in count:
		_luck[i] = randf()
		_men[i * PER_MAN + 12] = _luck[i]
		_men[i * PER_MAN + 14] = 0.95 + 0.1 * randf()
	var poses := ImageTexture.create_from_image(MODEL.poses)
	var skin := ImageTexture.create_from_image(MODEL.skin)
	for side in 2:
		var paint := ShaderMaterial.new()
		paint.shader = preload("res://shaders/soldier.gdshader")
		paint.set_shader_parameter("poses", poses)
		paint.set_shader_parameter("skin", skin)
		paint.set_shader_parameter("team", TEAM[side])
		_paints.append(paint)
		var shade := ShaderMaterial.new()
		shade.shader = preload("res://shaders/shade.gdshader")
		shade.render_priority = -1  # under the blood
		shade.set_shader_parameter("fall_row", float(MODEL.clips.fall[0]))
		shade.set_shader_parameter("cast", quality == 0)
		field.show_lie(shade)
		_paints.append(shade)
		for level in LEVELS:
			var group := MultiMesh.new()
			group.transform_format = MultiMesh.TRANSFORM_3D
			group.use_custom_data = true
			group.mesh = _with_shade(MODEL.meshes[level], paint, shade)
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


## One man sprinting on the spot, unarmed: a messenger. Move his node about.
func lone_runner() -> MeshInstance3D:
	var paint: ShaderMaterial = _paints[0].duplicate()
	paint.set_shader_parameter("lone_clip", Vector2(MODEL.clips.flee[0], MODEL.clips.flee[1]))
	var man := MeshInstance3D.new()
	man.mesh = MODEL.meshes[1]
	man.material_override = paint
	man.custom_aabb = AABB(Vector3(-1, 0, -1), Vector3(2, 2.2, 2))
	return man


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
	for i in _sides.size():
		var state := int(table[i * 4 + 2])
		var was := _state[i]
		var at := i * PER_MAN
		_men[at + 15] = 0.0
		if state == DEAD and was == DEAD:
			_men[at + 10] += _elapsed * _men[at + 11]
			for k in 4:  # the dead stay where they fell: his last step is over
				_men[at + k] = _men[at + 4 + k]
			continue
		var goal := _field.at(table[i * 4], table[i * 4 + 1])
		var turn := table[i * 4 + 3] + PI
		if state == DEAD:
			turn += (_luck[i] - 0.5) * 1.2  # nobody falls quite straight
		if was < 0:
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
	_elapsed = 0.0
	_since_sort = SORT_EVERY


func _choose_clip(i: int, was: int, speed: float) -> void:
	var clip := _clip[i]
	var luck := _luck[i]
	var at := i * PER_MAN
	var pace := 1.0
	var finished := _men[at + 10] >= absf(_men[at + 9]) - 1.0
	match _state[i]:
		DEAD:
			clip = "fall"
			pace = 1.0 + 0.5 * luck
		ROUTING:
			clip = "flee"
			pace = 0.9 + 0.2 * luck
		THROWING:
			clip = "throw"
			_drawn[i] = 1
		MELEE:
			_drawn[i] = 1
			if was != MELEE or (finished if clip in ONCE else randf() < 0.3):
				clip = FIGHTING.pick_random()
				if clip == _clip[i] and clip in ONCE:
					_play(i, clip)  # the same swing again, from the top
			pace = 0.65 + 0.35 * luck
		_:
			if clip in ONCE and not finished and speed < 1.5:
				pass
			elif speed > 2.6:
				clip = "charge" if _drawn[i] else "run"
				pace = speed / 3.4
			elif speed > 0.25:
				clip = "advance" if _drawn[i] else "walk"
				pace = clampf(speed / 1.35, 0.5, 1.8)
			else:
				clip = "ready" if _drawn[i] else "idle"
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
	var row: Array = MODEL.clips[clip]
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
		if _sides[i] == side and _state[i] != DEAD and _state[i] != ROUTING:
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
		var at := i * PER_MAN
		var gap := eye.distance_squared_to(Vector3(_men[at + 4], _men[at + 5], _men[at + 6]))
		var level := 0 if gap < near else 1 if gap < middle else 2
		buffers[_sides[i] * LEVELS + level].append_array(_men.slice(at, at + PER_MAN))
	for i in _groups.size():
		var group := _groups[i]
		group.visible_instance_count = buffers[i].size() / PER_MAN
		buffers[i].resize(group.instance_count * PER_MAN)
		group.buffer = buffers[i]
