extends "res://tools/troop_baker.gd"
## Builds art/soldiers/cavalry.res. Needs horse.res first:
##   godot --headless --path game --script res://tools/bake_cavalry.gd -- <art folder>
##
## Man and horse are one model, so a thousand riders cost no more to place than a
## thousand men and nobody can slip out of his saddle: each row of `poses` holds the
## horse's bones, then the rider's. The rider is "Roman Auxiliary Archer" by
## vinish.dev without bow, quiver or the skirt of his coat, in a legionary's helmet.

const HORSE := "res://art/soldiers/horse.res"
## name -> the horse's clip, how the rider sits, seconds (0: as long as the horse's).
const RIDES := {
	"idle": ["idle", "upright", 0.0], "walk": ["walk", "upright", 0.0], "trot": ["trot", "upright", 0.0],
	"gallop": ["gallop", "upright", 0.0], "ready": ["idle", "level", 0.0], "advance": ["walk", "level", 0.0],
	"canter": ["trot", "level", 0.0], "charge": ["gallop", "couched", 0.0], "flee": ["gallop", "low", 0.0],
	"spear_high": ["idle", "blow", 1.15], "spear_low": ["idle", "blow", 1.15], "rear": ["rear", "level", 0.0],
	"stagger": ["idle", "hit", 0.8], "winded": ["idle", "spent", 0.0], "fall": ["fall", "thrown", 2.4],
	"cheer": ["rear", "raised", 0.0],
}
const LEVEL := [Vector3(-0.36, 1.22, 0.05), Vector3(0.06, -0.04, 1.0), -0.15, 0.06, 0.0]
## Seconds, his right wrist, where the spear points, how far he turns and leans, and
## how far forward he moves (never, in a saddle). His hips are at 0.94.
const MOMENTS := {
	"upright": [[0.0, Vector3(-0.35, 1.08, 0.20), Vector3(-0.05, 1, 0.07), 0.0, 0.03, 0.0]],
	"level": [[0.0] + LEVEL],
	"couched": [[0.0, Vector3(-0.35, 1.20, 0.10), Vector3(0.10, -0.06, 1.0), -0.10, 0.32, 0.0]],
	"low": [[0.0, Vector3(-0.38, 1.06, 0.12), Vector3(-0.10, 0.02, 1.0), 0.0, 0.50, 0.0]],
	"spent": [[0.0, Vector3(-0.35, 1.02, 0.20), Vector3(-0.05, 1, 0.10), 0.0, 0.42, 0.0]],
	"raised": [[0.0, Vector3(-0.36, 1.86, 0.10), Vector3(-0.1, 1, 0.2), 0.0, 0.0, 0.0]],
	"thrown": [[0.0, Vector3(-0.38, 1.20, 0.10), Vector3(-0.2, 0.3, 1.0), 0.0, 0.1, 0.0]],
	"hit": [
		[0.0] + LEVEL, [0.15, Vector3(-0.44, 1.20, 0.0), Vector3(-0.15, 0.35, 1.0), -0.45, -0.38, 0.0],
		[0.30, Vector3(-0.44, 1.20, 0.0), Vector3(-0.15, 0.35, 1.0), -0.45, -0.34, 0.0], [0.8] + LEVEL,
	],
	"spear_high": [  # down at a man on foot
		[0.0] + LEVEL,
		[0.34, Vector3(-0.38, 1.80, -0.12), Vector3(0.0, -0.18, 1.0), -0.40, -0.05, 0.0],
		[0.48, Vector3(-0.36, 1.42, 0.50), Vector3(-0.08, -0.55, 1.0), 0.38, 0.34, 0.0],
		[0.60, Vector3(-0.36, 1.40, 0.50), Vector3(-0.08, -0.58, 1.0), 0.38, 0.34, 0.0],
		[1.15] + LEVEL,
	],
	"spear_low": [
		[0.0] + LEVEL,
		[0.34, Vector3(-0.42, 1.20, -0.22), Vector3(0.05, -0.14, 1.0), -0.50, 0.0, 0.0],
		[0.48, Vector3(-0.34, 1.20, 0.50), Vector3(-0.02, -0.26, 1.0), 0.38, 0.28, 0.0],
		[0.60, Vector3(-0.34, 1.20, 0.50), Vector3(-0.02, -0.28, 1.0), 0.38, 0.28, 0.0],
		[1.15] + LEVEL,
	],
}
const SADDLE := 0.126  # from the horse's back up to the rider's hips
const LANDS := Vector3(-1.35, 0.0, 0.35)  # where he's thrown
const FAR_HORSE := 560  # triangles

var _horse: SoldierModel
var _bones := 0  # the horse's
var _saddle_bone := -1


func _init() -> void:
	_out = "res://art/soldiers/cavalry.res"
	_from = "vinish/roman-and-greek-warriors/roman-auxiliary-archer.glb"
	_detail = [4200, 1500]
	_grid = 6
	_wants_helmet = true
	_crown = Vector3(0, 1.66, -0.01)
	_oval = Vector2(1.0, 0.98)
	_flat = 0.45
	_butt = 0.85
	_tip = 1.45
	_blocks = {
		"Hips": ["Cloth_Ochre", "Mail"], "Spine": ["Mail"], "Chest": ["Mail"], "Head": ["Plate", "Face_D", "Hair_Black"],
		"UpperArm_L": ["Mail", "Cloth_Ochre"], "LowerArm_L": ["Leather_Brown"], "Hand_L": ["Leather_Brown"],
		"UpperArm_R": ["Mail", "Cloth_Ochre"], "LowerArm_R": ["Leather_Brown"], "Hand_R": ["Leather_Brown"],
		"UpperLeg_L": ["Cloth_Brown"], "LowerLeg_L": ["Cloth_Brown"], "Foot_L": ["Leather_Brown"],
		"UpperLeg_R": ["Cloth_Brown"], "LowerLeg_R": ["Cloth_Brown"], "Foot_R": ["Leather_Brown"],
	}


func _gear(material: String, bone: int, point: Vector3) -> int:
	if _borrowing:
		return super(material, bone, point)
	var name := _body.get_bone_name(bone)
	match material:
		"Iron", "Bronze":  # the helmet
			return OMIT if name == "Head" else 0
		"Wood_Dark", "String", "Wood_Shaft", "Feather_White", "Feather_Red", "Leather_Black":
			return OMIT  # bow and quiver
		"Leather_Brown":
			return OMIT if name == "Chest" else 0
		"Cloth_Ochre":
			return OMIT if name.begins_with("UpperLeg") else 0
	return 0


# -- poses ---------------------------------------------------------------------


func _bake_poses(model: SoldierModel) -> void:
	_horse = load(HORSE)
	_bones = _horse.poses.get_width() / 3
	_body.reset_bone_poses()
	_body_player.play("Idle")
	_body_player.seek(0.0, true)
	var still := _own_pose()
	var library := _library_with("Death01")
	library[1].play("Death01")
	library[1].seek(library[1].get_animation("Death01").length - 0.01, true)
	var lying := _library_pose(library)
	for bone in lying.size():
		lying[bone] = Transform3D(Basis(Vector3.UP, 0.7), LANDS) * lying[bone]
	var all := PackedFloat32Array()
	var rows := 0
	for clip: String in RIDES:
		var ride: Array = RIDES[clip]
		var from: Array = _horse.clips[ride[0]]
		var count: int = int(ride[2] * FPS) if ride[2] else from[1]
		for frame in count:
			# A dying horse stands a while before he drops: come in just before.
			var row: int = from[0] + (int(from[1]) - count + frame if clip == "fall" else frame % int(from[1]))
			for x in _bones * 3:
				var texel := _horse.poses.get_pixel(x, row)
				all.append_array([texel.r, texel.g, texel.b, texel.a])
			_write_pose(all, _ride(still, lying, clip, row, frame, count))
		model.clips[clip] = [rows, count]
		rows += count
	model.poses = Image.create_from_data((_bones + _columns) * 3, rows, false, Image.FORMAT_RGBAF, all.to_byte_array())
	model.mounted = true
	print(rows, " frames")


func _ride(still: Array, lying: Array, clip: String, row: int, frame: int, count: int) -> Array:
	var style: String = RIDES[clip][1]
	var moments: Array = MOMENTS[clip if style == "blow" else style]
	var now: Array = _moment(moments, frame / FPS) if moments.size() > 1 else moments[0].slice(1)
	var back := _back_of(row)
	var pitch := back.get_euler().x
	var lean: float = now[3] - pitch * 0.75  # he keeps himself upright
	if style == "spent":
		lean += 0.05 * sin(TAU * BREATHS * frame / count)
	var pose := still.duplicate()
	_lean(pose, Basis(Vector3.UP, now[2]) * Basis(Vector3.RIGHT, lean), Vector3.ZERO)
	_straddle(pose)
	# His arms go where his body leans.
	var waist: Vector3 = _rest[_bone("Spine")]
	var tip := Transform3D(Basis(Vector3.RIGHT, lean - now[3]), waist) * Transform3D(Basis.IDENTITY, -waist)
	_reach(pose, "R", tip * (now[0] as Vector3), Vector3(-1.0, -0.4, -0.6))
	_close_fist(pose, "R", 0.6)
	var fights := style in ["level", "couched", "blow", "hit"]
	var rein := _reach(pose, "L", tip * Vector3(0.17, 1.15, 0.30 if fights else 0.26), Vector3(1.0, -0.5, -0.4))
	_close_fist(pose, "L", 0.6)
	pose.resize(_columns)
	pose[SHEATHED] = Transform3D(Basis.from_scale(Vector3.ZERO), Vector3(0, 1, 0))
	pose[SWORD] = pose[SHEATHED]
	pose[SHIELD] = _held_shield(Transform3D(
		Basis(Vector3.UP, 0.75 if fights else 1.25) * Basis(Vector3.RIGHT, -0.05), rein + Vector3(0.09, 0.02, -0.06)
	))
	_hold_spear(pose, now[1])
	var saddle := Transform3D(back, _horse.seat[row]) * Transform3D(Basis.IDENTITY, Vector3(0, SADDLE - _rest[0].y, -0.03))
	for column in pose.size():
		pose[column] = saddle * pose[column]
	if style == "thrown":
		_throw(pose, lying, float(frame) / count)
	return pose


## Which way the horse's back faces.
func _back_of(row: int) -> Basis:
	var bone := _saddled()
	var t: Array[Color] = []
	for k in 3:
		t.append(_horse.poses.get_pixel(bone * 3 + k, row))
	return Basis(
		Vector3(t[0].r, t[1].r, t[2].r), Vector3(t[0].g, t[1].g, t[2].g), Vector3(t[0].b, t[1].b, t[2].b)
	).orthonormalized()


## The bone his saddle is on: that of the point nearest the seat.
func _saddled() -> int:
	if _saddle_bone < 0:
		var arrays := _horse.meshes[0].surface_get_arrays(0)
		var seat := Vector3(0, _horse.seat[0].y, -0.02)
		var best := INF
		for i in arrays[Mesh.ARRAY_VERTEX].size():
			var gap: float = arrays[Mesh.ARRAY_VERTEX][i].distance_squared_to(seat)
			if gap < best:
				best = gap
				_saddle_bone = int(arrays[Mesh.ARRAY_CUSTOM0][i * 4])
	return _saddle_bone


## Out of the saddle as the horse goes down, and onto his back beside it.
func _throw(pose: Array, lying: Array, share: float) -> void:
	var gone := smoothstep(0.18, 0.62, share)
	for bone in _rest.size():
		var turn := Quaternion(pose[bone].basis.orthonormalized()).slerp(Quaternion(lying[bone].basis.orthonormalized()), gone)
		var spot: Vector3 = (pose[bone] * _rest[bone]).lerp(lying[bone] * _rest[bone], gone) + Vector3(0, 0.25 * sin(PI * gone), 0)
		pose[bone] = Transform3D(Basis(turn), spot) * Transform3D(Basis.IDENTITY, -_rest[bone])
	var flat := Transform3D(Basis(Vector3.UP, 0.4) * Basis(Vector3.BACK, -PI / 2), LANDS + Vector3(-0.1, 0.10, 1.5))
	var board: Transform3D = pose[SHIELD]
	var middle := _shield_home.affine_inverse() * _board_home
	var turned := Quaternion(board.basis.orthonormalized()).slerp(Quaternion((flat.basis * _shield_home.basis).orthonormalized()), gone)
	pose[SHIELD] = Transform3D(Basis(turned), (board * middle).lerp(flat.origin, gone)) * Transform3D(Basis.IDENTITY, -middle)
	var spear: Transform3D = pose[PILUM]
	var lies := _along(Vector3(-0.5, 0.0, 1.0).normalized(), Vector3.UP)
	pose[PILUM] = Transform3D(
		Basis(Quaternion(spear.basis.orthonormalized()).slerp(Quaternion(lies), gone)),
		spear.origin.lerp(LANDS + Vector3(-0.7, 0.03, 0.2), gone)
	)


# -- mesh ----------------------------------------------------------------------


func _add_kit(skin: Image, cell: int) -> void:
	_add_spear(skin, cell)
	_add_waist()


## Puts the horse in front of the man in every mesh.
func _finish(model: SoldierModel) -> void:
	var horses: Array[ArrayMesh] = [_horse.meshes[0], _horse.meshes[1], _far_horse()]
	for i in model.meshes.size():
		var man := model.meshes[i].surface_get_arrays(0)
		var grips: PackedFloat32Array = man[Mesh.ARRAY_CUSTOM0]
		for k in range(0, grips.size(), 2):
			grips[k] += _bones
		man[Mesh.ARRAY_CUSTOM0] = grips
		var both := ArrayMesh.new()
		for arrays: Array in [horses[i].surface_get_arrays(0), man]:
			both.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, model.meshes[i].surface_get_format(0) & ~0xff)
		model.meshes[i] = both
		print("horse ", both.surface_get_array_index_len(0) / 3, ", man ", both.surface_get_array_index_len(1) / 3)


func _far_horse() -> ArrayMesh:
	var arrays := _horse.meshes[1].surface_get_arrays(0)
	_points = arrays[Mesh.ARRAY_VERTEX]
	_normals = arrays[Mesh.ARRAY_NORMAL]
	_uvs = arrays[Mesh.ARRAY_TEX_UV]
	_looks = arrays[Mesh.ARRAY_TEX_UV2]
	_grips = arrays[Mesh.ARRAY_CUSTOM0]
	_indices = arrays[Mesh.ARRAY_INDEX]
	_tags = PackedColorArray()
	var tags: PackedByteArray = arrays[Mesh.ARRAY_CUSTOM1]
	for i in _points.size():
		_tags.append(Color8(tags[i * 4], tags[i * 4 + 1], tags[i * 4 + 2], tags[i * 4 + 3]))
	return _mesh(_thinned_arrays([[0, _indices.size(), 1.0]], FAR_HORSE))
