extends "res://tools/troop_baker.gd"
## Builds art/soldiers/triarius.res, the veterans of the third line:
##   godot --headless --path game --script res://tools/bake_triarius.gd -- <art folder>
##
## "Roman Centurion" by vinish.dev for his mail and greaves, without the cloak,
## the crest and the stick. His long spear, oval shield and plumes are added.
## Waiting, he kneels behind his shield with the spear planted, as Livy says.

const KIT := {  # see CLIPS in bake_soldier.gd
	"idle": ["own", ["Idle"], "spear"], "walk": ["own", ["Walk"], "spear"],
	"kneel": ["kneel", ["Idle_Shield_Loop"], "spear"],
	"ready": ["stab", ["Idle_Shield_Loop"], "spear"],
	"advance": ["march", ["Walk"], "spear"], "charge": ["march", ["Run"], "spear"],
	"jog": ["laden", ["Jog_Fwd_Loop"], "spear"], "flee": ["laden", ["Sprint_Loop"], "spear"],
	"spear_high": ["stab", ["Idle_Shield_Loop"], "spear"], "spear_low": ["stab", ["Idle_Shield_Loop"], "spear"],
	"bash": ["shield", ["Shield_OneShot"], "spear"], "stagger": ["guard", ["Hit_Chest"], "spear"],
	"winded": ["winded", ["Idle"], "spear"], "fall": ["dying", ["Death01"], "spear"],
	"cheer": ["guard", ["Idle_Shield_Loop"], "raised"],
}
const LEVEL := [Vector3(-0.36, 1.57, 0.04), Vector3(0.10, -0.05, 1.0), -0.15, 0.0, 0.0]
const THRUSTS := {  # see STABS in bake_soldier.gd
	"ready": [[0.0] + LEVEL, [3.0] + LEVEL],
	"spear_high": [  # over the rim, at the face
		[0.0] + LEVEL,
		[0.34, Vector3(-0.36, 1.70, -0.20), Vector3(0.10, -0.08, 1.0), -0.48, -0.06, -0.05],
		[0.48, Vector3(-0.14, 1.68, 0.44), Vector3(0.05, -0.16, 1.0), 0.40, 0.14, 0.15],
		[0.58, Vector3(-0.14, 1.67, 0.44), Vector3(0.05, -0.18, 1.0), 0.40, 0.14, 0.15],
		[1.15] + LEVEL,
	],
	"spear_low": [  # past the shield's edge, at the belly or thigh
		[0.0] + LEVEL,
		[0.36, Vector3(-0.42, 1.12, -0.20), Vector3(0.10, 0.02, 1.0), -0.52, 0.0, -0.05],
		[0.50, Vector3(-0.34, 1.16, 0.42), Vector3(0.10, -0.04, 1.0), 0.34, 0.16, 0.16],
		[0.60, Vector3(-0.34, 1.16, 0.42), Vector3(0.10, -0.05, 1.0), 0.34, 0.16, 0.16],
		[1.25] + LEVEL,
	],
}
## Which way the spear points when his arm just does what the animation says.
const POINTS := {
	"idle": Vector3(-0.03, 1, 0.04), "walk": Vector3(-0.05, 1, 0.16), "jog": Vector3(0.03, 0.14, 1),
	"flee": Vector3(-0.05, 0.05, 1), "stagger": Vector3(-0.05, 0.35, 1), "winded": Vector3(-0.02, 1, -0.05),
	"cheer": Vector3(-0.10, 1, 0.1), "kneel": Vector3(0.05, 0.80, 0.60),
}


func _init() -> void:
	_out = "res://art/soldiers/triarius.res"
	_from = "vinish/roman-and-greek-warriors/roman-centurion.glb"
	_clips = KIT
	_stabs = THRUSTS
	_grid = 6
	_helmets = ["Plate", "Gilt"]
	_crown = Vector3(0, 1.72, -0.01)
	_oval = Vector2(1.06, 1.12)
	_butt = 0.95
	_tip = 1.35
	_blocks = {
		"Hips": ["Cloth_Crimson", "Mail"], "Spine": ["Mail"], "Chest": ["Mail"], "Head": ["Plate", "Face_B", "Hair_Black"],
		"UpperArm_L": ["Mail", "Skin_3"], "LowerArm_L": ["Skin_3"], "Hand_L": ["Skin_3"],
		"UpperArm_R": ["Mail", "Skin_3"], "LowerArm_R": ["Skin_3"], "Hand_R": ["Skin_3"],
		"UpperLeg_L": ["Skin_3"], "LowerLeg_L": ["Plate"], "Foot_L": ["Leather_Brown"],
		"UpperLeg_R": ["Skin_3"], "LowerLeg_R": ["Plate"], "Foot_R": ["Leather_Brown"],
	}


func _gear(material: String, bone: int, point: Vector3) -> int:
	if _borrowing:
		return super(material, bone, point)
	var name := _body.get_bone_name(bone)
	match material:
		"Skin_3":  # his hips, which would show through a simpler skirt
			return OMIT if name.begins_with("UpperLeg") and point.y > 0.84 else 0
		"Crest_Red":
			return OMIT
		"Wood_Dark", "Bronze":
			return OMIT if name == "Hand_R" else 0
		"Cloth_Crimson":  # his cloak, but not his tunic
			return OMIT if name in ["Chest", "Spine"] or (name == "Hips" and (point.z < -0.20 or absf(point.x) > 0.262)) else 0
	return 0


func _finish_clip(poses: Array[Array], clip: String) -> void:
	if clip in ["advance", "charge"]:  # level over the shoulder, as in the line
		_blades.clear()
		for pose in poses:
			var chest: Vector3 = pose[_bone("Chest")] * _rest[_bone("Chest")] - _rest[_bone("Chest")]
			_reach(pose, "R", LEVEL[0] + chest, Vector3(-1.0, -0.35, -0.45))
			_close_fist(pose, "R", 0.55)
			_blades.append(LEVEL[1])
	elif clip == "kneel":
		_kneel(poses)


## Left foot forward, right knee on the ground, the shield stood in front of him.
func _kneel(poses: Array[Array]) -> void:
	_guards.clear()
	for i in poses.size():
		var pose := poses[i]
		var breath := 0.006 * sin(TAU * i / poses.size())
		var drop := Transform3D(Basis.IDENTITY, Vector3(0, 0.52 - _rest[_bone("UpperLeg_L")].y + breath, -0.06))
		var feet := {"L": Vector3(0.13, 0.087, 0.36), "R": Vector3(-0.12, 0.12, -0.46)}
		for bone in _rest.size():
			pose[bone] = drop * _still(pose, bone)
		for side: String in feet:
			var joints := [_bone("UpperLeg_" + side), _bone("LowerLeg_" + side), _bone("Foot_" + side)]
			_bend(pose, joints, pose[joints[0]] * _rest[joints[0]], feet[side], Vector3(0, 1, 1) if side == "L" else Vector3(-0.1, -1, 0.5))
			var flat := Basis.IDENTITY if side == "L" else Basis(Vector3.RIGHT, 1.05)
			pose[joints[2]] = Transform3D(flat, pose[joints[2]] * _rest[joints[2]]) * Transform3D(Basis.IDENTITY, -_rest[joints[2]])
		_lean(pose, Basis(Vector3.UP, -0.12) * Basis(Vector3.RIGHT, 0.10), Vector3.ZERO)
		_reach(pose, "L", Vector3(0.18, 0.74, 0.42), Vector3(1.0, 0.0, -0.4))
		_close_fist(pose, "L", 0.45)
		_reach(pose, "R", Vector3(-0.34, 0.68, 0.18), Vector3(-1.0, -0.4, -0.5))
		_close_fist(pose, "R", 0.55)
		_guards.append(Transform3D(Basis(Vector3.RIGHT, -0.10), Vector3(0.15, 0.62, 0.44)))


## The library's stance has his feet apart and turned; start from straight.
func _still(pose: Array, bone: int) -> Transform3D:
	return pose[bone] if _body.get_bone_name(bone) in ["Neck", "Head"] else Transform3D.IDENTITY


func _place_more(pose: Array, clip: String, share: float, frame: int) -> void:
	pose[SWORD] = pose[SWORD].scaled_local(Vector3.ZERO)  # his stays in its sheath
	var points: Vector3 = POINTS.get(clip, Vector3.FORWARD)
	if clip == "fall":
		points = Vector3(-0.1, 0.5, 1).lerp(Vector3(-0.5, 0.0, 1), smoothstep(0.1, 0.6, share))
	elif not POINTS.has(clip):
		points = _blades[frame]
	_hold_spear(pose, points)
	var at: Transform3D = pose[PILUM]
	if clip in ["idle", "walk", "winded", "kneel"]:  # its butt is on or near the ground
		at.origin.y = _butt * points.normalized().y + (0.12 if clip == "walk" else 0.0)
	elif clip == "fall":
		at.origin.y = lerpf(at.origin.y, 0.04, smoothstep(0.3, 0.8, share))
	pose[PILUM] = at


func _add_kit(skin: Image, cell: int) -> void:
	_add_spear(skin, cell)
	_add_plumes()


## Three tall feathers, as Polybius describes.
func _add_plumes() -> void:
	for side: float in [-1.0, 0.0, 1.0]:
		var points := PackedVector3Array()
		const ROWS := 7
		for row in ROWS:
			var up := float(row) / (ROWS - 1)
			var wide := 0.030 * sin(PI * clampf(0.12 + 0.80 * up, 0.0, 1.0))
			var middle := _crown + Vector3(side * (0.045 + 0.05 * up), 0.13 + 0.34 * up, -0.02 - 0.07 * up * up)
			points.append(middle - Vector3(wide, 0, 0.01 * wide))
			points.append(middle + Vector3(0, 0, 0.012))
			points.append(middle + Vector3(wide, 0, 0))
		_add_made(points, _sheet(points.size(), 3), Part.PLUMES, "Head")
