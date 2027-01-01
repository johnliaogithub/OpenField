extends "res://tools/bake_soldier.gd"
## What the other Romans share: an oval shield and a helmet borrowed from the
## legionary's model, and a thrusting spear.

const WOOD := Color(0.40, 0.27, 0.15)
const LENT := ["Bronze", "Shield_Back", "Scutum_A", "Plate"]  # what's borrowed is made of
const IRON := Color(0.42, 0.42, 0.43)

var _oval := Vector2.ZERO  # how much wider and taller than the legionary's; 0: no shield
var _flat := 1.0  # how much of its curve is left
var _wants_helmet := false
var _butt := 0.9  # metres of spear behind his hand
var _tip := 1.3

var _own := {}  # his own skeleton, while the legionary's is borrowed from
var _lent: MeshInstance3D  # the legionary
var _lent_home: Transform3D  # how the legionary carries his shield standing still
var _moved: Vector3  # from the legionary's left wrist to his
var _lent_box := AABB()
var _borrowing := false


func _measure_board(_part: MeshInstance3D) -> void:
	if not _oval:
		return
	var wrist := _shield_home * _rest[_bone("Hand_L")]
	_borrow(func() -> void:
		_body_player.play("Idle")
		_body_player.seek(0.0, true)
		_lent_home = _own_pose()[_bone("LowerArm_L")]
		_moved = wrist - _lent_home * _rest[_bone("Hand_L")]
		for s in _lent.mesh.get_surface_count():
			if _lent.mesh.surface_get_material(s).resource_name == "Shield_Back":
				var arrays := _lent.mesh.surface_get_arrays(s)
				for i in arrays[Mesh.ARRAY_VERTEX].size():
					var point: Vector3 = _lent_home * _rested(_lent, arrays, i)[0]
					_lent_box = _lent_box.expand(point) if i else AABB(point, Vector3.ZERO)
	)
	var middle := _lent_box.get_center()
	_board_home = _rounded(Vector3(_lent_box.end.x, middle.y, middle.z))


func _borrow(work: Callable) -> void:
	_own = {"body": _body, "player": _body_player, "rest": _rest.duplicate()}
	_rest.clear()
	var legionary := _open_body(BODY)
	_lent = legionary.find_children("*", "MeshInstance3D", true, false)[0]
	_borrowing = true
	work.call()
	_borrowing = false
	_body = _own.body
	_body_player = _own.player
	_rest.assign(_own.rest)
	legionary.queue_free()


## From the legionary's rectangle to an oval, both hanging at a man's left side.
func _rounded(point: Vector3) -> Vector3:
	var middle := _lent_box.get_center()
	var half := _lent_box.size / 2
	var across := clampf((point.z - middle.z) / half.z, -1.0, 1.0)
	var up := clampf((point.y - middle.y) / half.y, -1.0, 1.0)
	return Vector3(
		_lent_box.end.x + (point.x - _lent_box.end.x) * _flat,
		middle.y + up * sqrt(1.0 - across * across / 2) * half.y * _oval.y,
		middle.z + across * sqrt(1.0 - up * up / 2) * half.z * _oval.x
	) + _moved


func _gear(material: String, bone: int, _point: Vector3) -> int:
	if not _borrowing:
		return 0
	var name := _body.get_bone_name(bone)
	if name == "LowerArm_L" and _oval and material in ["Bronze", "Shield_Back", "Scutum_A"]:
		return SHIELD
	return 0 if name == "Head" and _wants_helmet and material in _helmets else OMIT


func _add_more(skin: Image, cell: int) -> void:
	var from := _points.size()
	_borrow(func() -> void:
		for s in _lent.mesh.get_surface_count():
			var name := _lent.mesh.surface_get_material(s).resource_name
			var which := LENT.find(name)
			if which >= 0:
				_add_surface(_lent, s, skin, cell + which)
	)
	var back := _shield_home.affine_inverse()
	var size: float = _rest[_bone("Head")].y / 1.581657  # the legionary's own
	for i in range(from, _points.size()):
		if int(_grips[i * 4]) == SHIELD:
			_points[i] = back * _rounded(_lent_home * _points[i])
			_normals[i] = (back.basis * _lent_home.basis * _normals[i]).normalized()
		else:
			_points[i] *= size
	_add_kit(skin, cell + LENT.size())


## And whatever only this kind of man has.
func _add_kit(_skin: Image, _cell: int) -> void:
	pass


## What's under his belt: simpler mail leaves slits there that you could see through.
func _add_waist() -> void:
	var points := PackedVector3Array()
	const ROUND := 13
	for row: Array in [[0.93, 0.150, 0.096], [1.07, 0.138, 0.088]]:
		for i in ROUND:
			var angle := TAU * i / (ROUND - 1)
			points.append(Vector3(sin(angle) * row[1], row[0], cos(angle) * row[2] - 0.008))
	_add_made(points, _sheet(points.size(), ROUND), Part.BODY, "Hips")


## An ash shaft with a leaf-shaped head and an iron butt, along +Y from his hand.
func _add_spear(skin: Image, cell: int) -> void:
	_fill_cell(skin, cell, WOOD)
	_fill_cell(skin, cell + 1, IRON)
	_add_rings([[0.06 - _butt, 0.014, 0.014], [_tip - 0.24, 0.013, 0.013]], cell, 0.0, PILUM, "Shaft")
	_add_rings([[_tip - 0.30, 0.017, 0.017], [_tip - 0.17, 0.034, 0.008], [_tip, 0.001, 0.001]], cell + 1, 0.6, PILUM, "Point")
	_add_rings([[-_butt, 0.001, 0.001], [0.12 - _butt, 0.018, 0.018]], cell + 1, 0.4, PILUM, "Point")


func _block_gear(all: Array) -> void:
	_add_block(all, PILUM, "Shaft", Vector3.UP, 3)
	_add_block(all, PILUM, "Point", Vector3.UP, 3)


## Where his right palm is.
func _palm(pose: Array) -> Vector3:
	var hand := _bone("Hand_R")
	var along := (_rest[hand] - _rest[_bone("LowerArm_R")]).normalized()
	return pose[hand] * (_rest[hand] + along * 0.085)


func _hold_spear(pose: Array, points: Vector3) -> void:
	points = points.normalized()
	pose[PILUM] = Transform3D(_along(points, Vector3.RIGHT if absf(points.x) < 0.9 else Vector3.UP), _palm(pose))
