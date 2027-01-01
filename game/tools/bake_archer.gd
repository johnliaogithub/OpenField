extends "res://tools/troop_baker.gd"
## Builds art/soldiers/archer.res:
##   godot --headless --path game --script res://tools/bake_archer.gd -- <art folder>
##
## "Roman Auxiliary Archer" by vinish.dev. His bow is his own; the string that
## bends, the arrow and how he shoots are ours. Close up he fights with a sword.

enum { BOW = SHIELD + 1, STRING_TOP, STRING_LOW }
const KIT := {  # see CLIPS in bake_soldier.gd
	"idle": ["own", ["Idle"], ""], "walk": ["own", ["Walk"], ""],
	"jog": ["laden", ["Jog_Fwd_Loop"], ""], "flee": ["laden", ["Sprint_Loop"], ""],
	"nocked": ["bow", ["Idle_Shield_Loop"], ""], "loose": ["bow", ["Idle_Shield_Loop"], ""],
	"ready": ["stab", ["Idle_Shield_Loop"], "sword"],
	"thrust": ["stab", ["Idle_Shield_Loop"], "sword"], "plunge": ["stab", ["Idle_Shield_Loop"], "sword"],
	"stagger": ["guard", ["Hit_Chest"], "sword"], "winded": ["winded", ["Idle"], ""],
	"fall": ["dying", ["Death01"], ""], "cheer": ["bow", ["Idle_Shield_Loop"], ""],
}
const LOW := [Vector3(-0.33, 1.14, 0.18), Vector3(0.12, 0.28, 1.0), -0.10, 0.04, 0.0]
## The sword: see STABS in bake_soldier.gd. The bow, for each moment: seconds, his
## left wrist, which way an arrow would fly, which way the bow's top leans, how far
## he turns and leans, metres the string is pulled, his right wrist when it's not on
## the string, and how much it is.
const BLOWS := {
	"ready": [[0.0] + LOW, [2.4] + LOW],
	"thrust": [
		[0.0] + LOW,
		[0.26, Vector3(-0.36, 1.12, -0.10), Vector3(0.12, 0.10, 1.0), -0.45, 0.0, -0.05],
		[0.38, Vector3(-0.08, 1.24, 0.50), Vector3(0.06, 0.02, 1.0), 0.48, 0.14, 0.16],
		[0.47, Vector3(-0.08, 1.24, 0.50), Vector3(0.06, 0.0, 1.0), 0.48, 0.14, 0.16],
		[1.0] + LOW,
	],
	"plunge": [
		[0.0] + LOW,
		[0.32, Vector3(-0.30, 1.76, -0.02), Vector3(0.10, 0.10, 1.0), -0.35, -0.08, -0.03],
		[0.46, Vector3(-0.07, 1.52, 0.44), Vector3(0.04, -0.62, 1.0), 0.42, 0.20, 0.15],
		[0.57, Vector3(-0.07, 1.50, 0.44), Vector3(0.04, -0.68, 1.0), 0.42, 0.20, 0.15],
		[1.2] + LOW,
	],
	"nocked": [
		[0.0, Vector3(0.20, 1.10, 0.38), Vector3(0.10, -0.42, 1.0), Vector3(0.55, 1.0, 0.3), -0.45, 0.06, 0.02, Vector3.ZERO, 1.0],
		[3.0, Vector3(0.20, 1.10, 0.38), Vector3(0.10, -0.42, 1.0), Vector3(0.55, 1.0, 0.3), -0.45, 0.06, 0.02, Vector3.ZERO, 1.0],
	],
	"loose": [
		[0.0, Vector3(0.10, 1.34, 0.56), Vector3(0.12, 0.05, 1.0), Vector3(0.15, 1.0, 0), -0.85, 0.0, 0.10, Vector3(-0.26, 1.52, -0.06), 1.0],
		[0.42, Vector3(0.06, 1.56, 0.62), Vector3(0.13, 0.20, 1.0), Vector3(0.05, 1.0, 0), -1.05, -0.06, 0.44, Vector3(-0.26, 1.52, -0.06), 1.0],
		[0.62, Vector3(0.06, 1.57, 0.62), Vector3(0.13, 0.21, 1.0), Vector3(0.05, 1.0, 0), -1.05, -0.06, 0.46, Vector3(-0.26, 1.52, -0.06), 1.0],
		[0.68, Vector3(0.06, 1.57, 0.63), Vector3(0.13, 0.21, 1.0), Vector3(0.05, 1.0, 0), -1.08, -0.06, 0.0, Vector3(-0.28, 1.52, -0.12), 0.0],
		[1.00, Vector3(0.06, 1.54, 0.62), Vector3(0.13, 0.15, 1.0), Vector3(0.10, 1.0, 0), -1.05, -0.05, 0.0, Vector3(-0.30, 1.50, -0.14), 0.0],
		[1.40, Vector3(0.16, 1.20, 0.46), Vector3(0.12, -0.20, 1.0), Vector3(0.40, 1.0, 0.1), -0.70, 0.05, 0.0, Vector3(-0.19, 1.60, -0.14), 0.0],
		[1.85, Vector3(0.18, 1.16, 0.42), Vector3(0.12, -0.25, 1.0), Vector3(0.45, 1.0, 0.1), -0.60, 0.06, 0.0, Vector3(-0.10, 1.28, 0.30), 0.0],
		[2.10, Vector3(0.18, 1.16, 0.42), Vector3(0.12, -0.20, 1.0), Vector3(0.40, 1.0, 0.1), -0.60, 0.06, 0.02, Vector3(-0.10, 1.28, 0.30), 1.0],
		[2.60, Vector3(0.10, 1.34, 0.56), Vector3(0.12, 0.05, 1.0), Vector3(0.15, 1.0, 0), -0.85, 0.0, 0.10, Vector3(-0.26, 1.52, -0.06), 1.0],
	],
	"cheer": [
		[0.0, Vector3(0.36, 1.86, 0.10), Vector3(0.3, 0.0, 1.0), Vector3(-0.1, 1, 0), 0.0, -0.05, 0.0, Vector3(-0.32, 1.10, 0.05), 0.0],
		[0.4, Vector3(0.34, 1.72, 0.18), Vector3(0.3, 0.0, 1.0), Vector3(0.1, 1, 0.2), 0.1, 0.0, 0.0, Vector3(-0.32, 1.10, 0.05), 0.0],
		[0.8, Vector3(0.36, 1.86, 0.10), Vector3(0.3, 0.0, 1.0), Vector3(-0.1, 1, 0), 0.0, -0.05, 0.0, Vector3(-0.32, 1.10, 0.05), 0.0],
	],
}
const RELEASED := 0.65  # seconds into "loose"; army.gd needs to know (LOOSED_S)
const DRAWN_OUT := 1.45  # the next arrow is out of the quiver
## How the bow lies in his hand otherwise: where an arrow would fly, and its top.
const CARRIED := {
	"idle": [Vector3(0.25, -0.5, 0.8), Vector3(0.0, 0.85, 0.5)], "walk": [Vector3(0.25, -0.5, 0.8), Vector3(0.0, 0.8, 0.6)],
	"jog": [Vector3(0.1, -1.0, 0.2), Vector3(0.05, 0.2, 1.0)], "flee": [Vector3(0.1, -1.0, 0.2), Vector3(0.05, 0.1, 1.0)],
	"winded": [Vector3(0.2, -1.0, 0.2), Vector3(0.1, 0.25, 1.0)], "fall": [Vector3(1.0, -0.1, 0.1), Vector3(0.1, 0.1, 1.0)],
}
const AT_SIDE := [Vector3(0.5, -0.5, 0.8), Vector3(0.35, 0.8, 0.5)]  # while the sword is out
const ARROW := 0.76  # metres

var _top: Vector3  # the ends of his bow, its grip, and the way it faces, at rest
var _low: Vector3
var _grip: Vector3
var _faces: Basis
var _aimed: Array[Array] = []  # what the bow does in each frame of this clip


func _init() -> void:
	_out = "res://art/soldiers/archer.res"
	_from = "vinish/roman-and-greek-warriors/roman-auxiliary-archer.glb"
	_clips = KIT
	_stabs = BLOWS
	_columns = STRING_LOW + 1
	_grid = 6
	_helmets = ["Iron", "Bronze"]
	_crown = Vector3(0, 1.66, -0.01)
	_blocks = {
		"Hips": ["Cloth_Ochre", "Mail"], "Spine": ["Mail"], "Chest": ["Mail", "Leather_Black"], "Head": ["Iron", "Face_D", "Hair_Black"],
		"UpperArm_L": ["Mail", "Cloth_Ochre"], "LowerArm_L": ["Leather_Brown"], "Hand_L": ["Leather_Brown"],
		"UpperArm_R": ["Mail", "Cloth_Ochre"], "LowerArm_R": ["Leather_Brown"], "Hand_R": ["Leather_Brown"],
		"UpperLeg_L": ["Cloth_Ochre"], "LowerLeg_L": ["Cloth_Brown"], "Foot_L": ["Leather_Brown"],
		"UpperLeg_R": ["Cloth_Ochre"], "LowerLeg_R": ["Cloth_Brown"], "Foot_R": ["Leather_Brown"],
	}


func _gear(material: String, bone: int, _point: Vector3) -> int:
	if _body.get_bone_name(bone) == "Hand_L":
		if material in ["Wood_Dark", "Leather_Black"]:
			return BOW
		if material == "String":  # ours bends
			return OMIT
	return 0


## Finds the bow's ends and grip as it was modelled.
func _measure_board(part: MeshInstance3D) -> void:
	var wood: Array[Vector3] = []
	_low = Vector3.ONE * 9
	_top = -_low
	for s in part.mesh.get_surface_count():
		var name := part.mesh.surface_get_material(s).resource_name
		if name not in ["String", "Wood_Dark"]:
			continue
		var arrays := part.mesh.surface_get_arrays(s)
		for i in arrays[Mesh.ARRAY_VERTEX].size():
			var point: Vector3 = _rested(part, arrays, i)[0]
			if name == "Wood_Dark":
				wood.append(point)
			elif point.y < _low.y:
				_low = point
			if name == "String" and point.y > _top.y:
				_top = point
	var middle := (_top + _low) / 2
	var up := (_top - _low).normalized()
	var near := wood.filter(func(point: Vector3) -> bool: return absf((point - middle).dot(up)) < 0.10)
	_grip = Vector3.ZERO
	for point: Vector3 in near:
		_grip += point / near.size()
	var ahead := _grip - middle
	_faces = _facing(ahead, up)
	print("bow: ", _top.distance_to(_low), " m, string ", ahead.length(), " m behind the grip")


static func _facing(ahead: Vector3, up: Vector3) -> Basis:
	ahead = ahead.normalized()
	var aside := up.cross(ahead).normalized()
	return Basis(aside, ahead.cross(aside), ahead)


## With the sword out, the bow waits at his left side.
func _guard(poses: Array[Array], _kind: String) -> void:
	_guards.clear()
	for pose in poses:
		var moved: Vector3 = pose[_bone("Chest")] * _rest[_bone("Chest")] - _rest[_bone("Chest")]
		_reach(pose, "L", Vector3(0.36, 1.04, 0.16) + moved, Vector3(0.9, -0.2, -0.6))
		_close_fist(pose, "L", 0.6)
		_guards.append(Transform3D.IDENTITY)


func _finish_clip(poses: Array[Array], clip: String) -> void:
	_aimed.clear()
	if clip == "winded":  # nothing to lean on but his knees
		for pose in poses:
			_reach(pose, "L", pose[_bone("LowerLeg_L")] * _rest[_bone("LowerLeg_L")] + Vector3(0.04, 0.16, 0.05), Vector3(1.0, 0.2, -0.4))
			_close_fist(pose, "L", 0.6)
	if _clips[clip][0] != "bow":
		return
	_guards.clear()
	for i in poses.size():
		var now := _moment(BLOWS[clip], i / FPS)
		var pose := poses[i]
		_guards.append(Transform3D.IDENTITY)
		_lean(pose, Basis(Vector3.UP, now[3]) * Basis(Vector3.RIGHT, now[4]), Vector3.ZERO)
		_reach(pose, "L", now[0], Vector3(0.6, -1.0, -0.2))
		_close_fist(pose, "L", 0.6)
		_aimed.append(now)


func _place_more(pose: Array, clip: String, share: float, frame: int) -> void:
	var hidden := Transform3D(Basis.from_scale(Vector3.ZERO), Vector3(0, 1, 0))
	var way: Array = CARRIED.get(clip, AT_SIDE)
	var pull := 0.0
	if _aimed:
		way = [_aimed[frame][1], _aimed[frame][2]]
		pull = _aimed[frame][5]
	var hand := _bone("Hand_L")
	var along := (_rest[hand] - _rest[_bone("LowerArm_L")]).normalized()
	var at: Vector3 = pose[hand] * (_rest[hand] + along * 0.075)
	if clip == "fall":
		at.y = lerpf(at.y, 0.03, smoothstep(0.3, 0.7, share))
	pose[BOW] = Transform3D(_facing(way[0], way[1]) * _faces.inverse(), at) * Transform3D(Basis.IDENTITY, -_grip)
	var top: Vector3 = pose[BOW] * _top
	var low: Vector3 = pose[BOW] * _low
	var nock := (top + low) / 2 - (way[0] as Vector3).normalized() * pull
	pose[STRING_TOP] = _stretched(top, nock)
	pose[STRING_LOW] = _stretched(low, nock)
	pose[PILUM] = hidden
	if _aimed:
		var on: float = _aimed[frame][7]
		var flies: Vector3 = (way[0] as Vector3).normalized()
		var pinch := nock - flies * 0.10 + Vector3(-0.02, 0.0, 0.0)
		_reach(pose, "R", (_aimed[frame][6] as Vector3).lerp(pinch, on), Vector3(-1.0, 0.15 if pull > 0.2 else -0.6, -0.5))
		_close_fist(pose, "R", 0.7)
		var seconds := frame / FPS
		if clip == "nocked" or (clip == "loose" and (seconds < RELEASED or seconds > DRAWN_OUT)):
			var out := Vector3(0.3, -1.0, 0.1).lerp(flies, smoothstep(DRAWN_OUT, 1.85, seconds)) if clip == "loose" and seconds > 1.0 else flies
			pose[PILUM] = Transform3D(_along(out.normalized(), Vector3.RIGHT), _palm(pose).lerp(nock, on))


## The piece of string from `from` to `to`: it's modelled 1 m long.
static func _stretched(from: Vector3, to: Vector3) -> Transform3D:
	var way := to - from
	var aside := way.cross(Vector3.RIGHT if absf(way.normalized().x) < 0.9 else Vector3.UP).normalized()
	return Transform3D(Basis(aside, way, aside.cross(way.normalized())), from)


func _add_more(skin: Image, cell: int) -> void:
	_add_waist()
	_fill_cell(skin, cell, Color(0.62, 0.55, 0.42))
	_fill_cell(skin, cell + 1, WOOD)
	_fill_cell(skin, cell + 2, IRON)
	_fill_cell(skin, cell + 3, Color(0.75, 0.70, 0.62))
	for column: int in [STRING_TOP, STRING_LOW]:
		_add_rings([[0.0, 0.003, 0.003], [1.0, 0.003, 0.003]], cell, 0.0, column, "Shaft")
	_add_rings([[0.0, 0.005, 0.005], [ARROW - 0.03, 0.005, 0.005]], cell + 1, 0.0, PILUM, "Shaft")
	_add_rings([[ARROW - 0.04, 0.012, 0.004], [ARROW, 0.001, 0.001]], cell + 2, 0.5, PILUM, "Point")
	_add_rings([[0.02, 0.016, 0.001], [0.13, 0.010, 0.001]], cell + 3, 0.0, PILUM, "Shaft")


func _block_gear(all: Array) -> void:
	_add_block(all, BOW, "Wood_Dark", (_top - _low).normalized(), 3)
	_add_block(all, SWORD, "Blade", Vector3.UP, 3)
