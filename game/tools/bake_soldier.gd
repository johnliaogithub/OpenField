extends "res://tools/baker.gd"
## Builds art/soldiers/legionary.res. Only needed again if this file changes:
##   godot --headless --path game --script res://tools/bake_soldier.gd -- <art folder>
##
## Body: "Roman Legionary" by vinish.dev. Fighting and dying: Quaternius'
## Universal Animation Library 1 and 2. The two have different skeletons, so
## each bone copies how far the library's bone has turned from its rest pose.
##
## The other Romans are baked by scripts that extend this one and change the
## variables below: bake_triarius.gd, bake_archer.gd and bake_cavalry.gd.

const OUT := "res://art/soldiers/legionary.res"
const BODY := "legionary/roman-legionary.glb"
const LIBRARIES := [
	"quaternius/one/Animation Library[Standard]/Godot/AnimationLibrary_Godot_Standard.glb",
	"quaternius/two/Universal Animation Library 2 [Standard]/Unreal-Godot/UAL2_Standard.glb",
]
const DETAIL := [6000, 1800]  # triangles; the far one is built from blocks
## The far soldier: each of these becomes one tapered block. Bone -> materials.
const BLOCKS := {
	"Hips": ["Cloth_Crimson", "Plate"], "Spine": ["Plate"], "Chest": ["Plate"], "Head": ["Plate", "Face_A", "Hair_Dark_Brown"],
	"UpperArm_L": ["Plate", "Cloth_Crimson", "Skin_2"], "LowerArm_L": ["Skin_2"], "Hand_L": ["Skin_2"],
	"UpperArm_R": ["Plate", "Cloth_Crimson", "Skin_2"], "LowerArm_R": ["Skin_2"], "Hand_R": ["Skin_2"],
	"UpperLeg_L": ["Skin_2"], "LowerLeg_L": ["Skin_2"], "Foot_L": ["Leather_Brown"],
	"UpperLeg_R": ["Skin_2"], "LowerLeg_R": ["Skin_2"], "Foot_R": ["Leather_Brown"],
}
const TRUNK := ["Hips", "Spine", "Chest", "Head"]
## Thin parts keep finer detail than the trunk, or they'd be merged away.
const FINENESS := {
	"Head": 0.6, "UpperArm_L": 0.5, "LowerArm_L": 0.4, "Hand_L": 0.5, "UpperArm_R": 0.5,
	"LowerArm_R": 0.4, "Hand_R": 0.5, "UpperLeg_L": 0.6, "UpperLeg_R": 0.6,
	"LowerLeg_L": 0.5, "LowerLeg_R": 0.5, "Foot_L": 0.6, "Foot_R": 0.6,
}

## Our bone -> [the first library's name, the second's].
const SAME := {
	"Hips": ["DEF-hips", "pelvis"], "Spine": ["DEF-spine.002", "spine_02"],
	"Chest": ["DEF-spine.003", "spine_03"], "Neck": ["DEF-neck", "neck_01"],
	"Head": ["DEF-head", "Head"],
	"UpperArm_L": ["DEF-upper_arm.L", "upperarm_l"], "LowerArm_L": ["DEF-forearm.L", "lowerarm_l"],
	"Hand_L": ["DEF-hand.L", "hand_l"],
	"UpperArm_R": ["DEF-upper_arm.R", "upperarm_r"], "LowerArm_R": ["DEF-forearm.R", "lowerarm_r"],
	"Hand_R": ["DEF-hand.R", "hand_r"],
	"UpperLeg_L": ["DEF-thigh.L", "thigh_l"], "LowerLeg_L": ["DEF-shin.L", "calf_l"],
	"Foot_L": ["DEF-foot.L", "foot_l"],
	"UpperLeg_R": ["DEF-thigh.R", "thigh_r"], "LowerLeg_R": ["DEF-shin.R", "calf_r"],
	"Foot_R": ["DEF-foot.R", "foot_r"],
}
## His arms rest pointing down and theirs straight out: line them up first.
const LIMBS := {
	"UpperArm_L": "LowerArm_L", "LowerArm_L": "Hand_L", "Hand_L": "",
	"UpperArm_R": "LowerArm_R", "LowerArm_R": "Hand_R", "Hand_R": "",
}
const OWN := ["own", "march", "riding", "winded"]  # the body's moves, not the libraries'
const GUARDED := ["guard", "shield", "march", "stab"]  # the shield is held up in front
## Where his left fist holds it, from the middle of his chest.
const GRIP := Vector3(0.15, -0.16, 0.36)
const SHAFT := Vector3(0.594, 0.801, 0.069)  # which way the javelin points at rest
const KNUCKLES := 0.115  # metres from his wrist to the back of the board
const SMOOTH := 4  # frames each way
## The libraries' men run faster than ours: how much of each stride to keep. The
## speeds they then suit are in army.gd (PACES).
const STRIDES := {
	"run": 0.7, "charge": 0.7, "jog": 0.45, "jog_sword": 0.45,
	"flee": 0.5, "flee_sword": 0.5,
}
const BREATHS := 3  # in the four seconds a winded man is shown for
## Extra "bones" after the real ones, for what he carries.
enum { PILUM = 17, SWORD, SHEATHED, SHIELD }
const OMIT := -1  # from _gear: leave it off altogether

## name -> where from, which source clips, what's in his right hand.
## "own" clips are the body's; the rest are the libraries'. A number trims the end.
const CLIPS := {
	"idle": ["own", ["Idle"], "pilum"],
	"walk": ["own", ["Walk"], "pilum"],
	"run": ["own", ["Run"], "pilum"],
	"ready": ["stab", ["Idle_Shield_Loop"], "sword"],
	"advance": ["march", ["Walk"], "sword"],
	"charge": ["march", ["Run"], "sword"],
	"rest": ["own", ["Idle"], "sword"],
	"stroll": ["own", ["Walk"], "sword"],
	"jog": ["laden", ["Jog_Fwd_Loop"], "pilum"],
	"jog_sword": ["laden", ["Jog_Fwd_Loop"], "sword"],
	"throw": ["guard", ["OverhandThrow"], "thrown"],
	"thrust": ["stab", ["Idle_Shield_Loop"], "sword"],
	"plunge": ["stab", ["Idle_Shield_Loop"], "sword"],
	"jab": ["stab", ["Idle_Shield_Loop"], "sword"],
	"bash": ["shield", ["Shield_OneShot"], "sword"],
	"stagger": ["guard", ["Hit_Chest"], "sword"],
	"flee": ["laden", ["Sprint_Loop"], "pilum"],
	"flee_sword": ["laden", ["Sprint_Loop"], "sword"],
	"winded": ["winded", ["Idle"], "pilum"],
	"winded_sword": ["winded", ["Idle"], "sword"],
	"fall": ["dying", ["Death01"], ""],
	"ride": ["riding", ["Idle"], ""],
	"cheer": ["guard", ["Idle_Shield_Loop"], "raised"],
}

## The blows are our own: he stands upright behind his shield and stabs over its
## rim. Each moment: seconds, his right wrist, which way the blade points, how far
## the shoulders turn (more brings the right one forward), lean, weight forward.
const OVER_RIM := [Vector3(-0.35, 1.58, 0.05), Vector3(0.14, 0.03, 1.0), -0.15, 0.0, 0.0]
const STABS := {
	"ready": [[0.0] + OVER_RIM, [2.4] + OVER_RIM],
	"thrust": [  # at the face
		[0.0] + OVER_RIM,
		[0.24, Vector3(-0.37, 1.64, -0.12), Vector3(0.12, -0.04, 1.0), -0.42, -0.05, -0.04],
		[0.36, Vector3(-0.10, 1.64, 0.45), Vector3(0.06, -0.06, 1.0), 0.45, 0.12, 0.14],
		[0.45, Vector3(-0.10, 1.63, 0.45), Vector3(0.06, -0.08, 1.0), 0.45, 0.12, 0.14],
		[1.0] + OVER_RIM,
	],
	"plunge": [  # down behind the other man's shield
		[0.0] + OVER_RIM,
		[0.30, Vector3(-0.30, 1.84, -0.04), Vector3(0.10, -0.30, 1.0), -0.35, -0.08, -0.03],
		[0.43, Vector3(-0.07, 1.74, 0.42), Vector3(0.04, -0.62, 1.0), 0.42, 0.17, 0.15],
		[0.55, Vector3(-0.07, 1.72, 0.42), Vector3(0.04, -0.66, 1.0), 0.42, 0.17, 0.15],
		[1.2] + OVER_RIM,
	],
	"jab": [  # short and quick
		[0.0] + OVER_RIM,
		[0.13, Vector3(-0.36, 1.61, -0.05), Vector3(0.12, 0.0, 1.0), -0.25, 0.0, -0.02],
		[0.23, Vector3(-0.13, 1.67, 0.37), Vector3(0.09, -0.06, 1.0), 0.28, 0.06, 0.07],
		[0.30, Vector3(-0.13, 1.67, 0.37), Vector3(0.09, -0.06, 1.0), 0.28, 0.06, 0.07],
		[0.75] + OVER_RIM,
	],
}

var _out := OUT
var _from := BODY
var _clips := CLIPS
var _stabs := STABS
var _columns := SHIELD + 1  # bones and what he carries
var _detail := DETAIL
var _blocks := BLOCKS
var _crown := Vector3(0, 1.70, -0.01)  # the middle of his head, for crests
var _helmets := ["Plate", "Bronze"]  # what his helmet is made of
var _grid := 4  # the picture is this many squares each way, one for each material

var _blades: Array[Vector3] = []  # which way the sword points, per frame of a stab
var _libraries := []  # [skeleton, player]
var _guards: Array[Transform3D] = []  # where the shield is, per frame of this clip
var _shield_home: Transform3D  # how he carries it standing still
var _hands_home := {}  # side -> where that wrist is then, from the middle of his chest
var _board_home: Vector3  # the middle of its back, once turned that way


func _initialize() -> void:
	await process_frame  # animations only play once the tree is running
	var body := _open_body(_from)
	for path: String in LIBRARIES:
		var library := _open(_art().path_join(path))
		_libraries.append([
			library.find_children("*", "Skeleton3D", true, false)[0],
			library.find_children("*", "AnimationPlayer", true, false)[0],
		])
	var model := SoldierModel.new()
	var part: MeshInstance3D = body.find_children("*", "MeshInstance3D", true, false)[0]
	_find_shield(part)
	_bake_poses(model)
	_bake_mesh(model, part)
	_finish(model)
	_save(model, _out)
	quit()


## A chance to add to the whole thing before it's saved.
func _finish(_model: SoldierModel) -> void:
	pass


# -- poses ---------------------------------------------------------------------


## His shield hangs flat against his left side: remember where its grip is.
func _find_shield(part: MeshInstance3D) -> void:
	_body_player.play("Idle")
	_body_player.seek(0.0, true)
	var still := _own_pose()
	_shield_home = still[_bone("LowerArm_L")]
	for side: String in ["L", "R"]:
		_hands_home[side] = still[_bone("Hand_" + side)] * _rest[_bone("Hand_" + side)] - still[_bone("Chest")] * _rest[_bone("Chest")]
	_measure_board(part)


func _measure_board(part: MeshInstance3D) -> void:
	var box := AABB()
	for s in part.mesh.get_surface_count():
		if part.mesh.surface_get_material(s).resource_name != "Shield_Back":
			continue
		var arrays := part.mesh.surface_get_arrays(s)
		for i in arrays[Mesh.ARRAY_VERTEX].size():
			var point: Vector3 = _shield_home * _rested(part, arrays, i)[0]
			box = AABB(point, Vector3.ZERO) if i == 0 else box.expand(point)
	_board_home = box.get_center()
	_board_home.x = box.end.x  # its middle bulges outward
	print("shield: ", box)


func _bake_poses(model: SoldierModel) -> void:
	var rows := 0
	var all := PackedFloat32Array()
	for clip: String in _clips:
		var kind: String = _clips[clip][0]
		var held: String = _clips[clip][2]
		var poses: Array[Array] = []
		for source: String in _clips[clip][1]:
			var library := _library_with(source)
			var player: AnimationPlayer = _body_player if kind in OWN else library[1]
			var length: float = _stabs[clip][-1][0] if _stabs.has(clip) else player.get_animation(source).length
			if kind in OWN:  # or bones this clip leaves alone keep the last one's pose
				_body.reset_bone_poses()
			player.play(source)
			for frame in maxi(2, int(length * FPS)):
				player.seek(fmod(minf(frame / FPS, length - 0.001), player.get_animation(source).length), true)
				poses.append(_own_pose() if kind in OWN else _library_pose(library))
		if STRIDES.has(clip):
			_shorten(poses, STRIDES[clip])
		if kind == "stab":
			_stab(poses, _stabs[clip])
		elif kind == "shield":
			_keep_sword_high(poses)
		elif kind == "laden":
			_lade(poses)
		elif kind == "own" and held == "sword":
			for pose in poses:  # clear of his tunic, or it would hide the hilt
				var wrist: Vector3 = pose[_bone("Hand_R")] * _rest[_bone("Hand_R")]
				_reach(pose, "R", wrist + Vector3(-0.06, 0.02, 0.04), Vector3(-0.6, 0.0, -1.0))
				_close_fist(pose, "R", 0.55)
		elif kind == "winded":
			_wind(poses, held)
		if kind in GUARDED:
			_guard(poses, kind)
		_finish_clip(poses, clip)
		for i in poses.size():
			_place_gear(poses[i], kind, held, float(i) / poses.size(), i)
			_place_more(poses[i], clip, float(i) / poses.size(), i)
			_write_pose(all, poses[i])
		model.clips[clip] = [rows, poses.size()]
		rows += poses.size()
	model.poses = Image.create_from_data(
		_columns * 3, rows, false, Image.FORMAT_RGBAF, all.to_byte_array()
	)
	print(rows, " frames")


## Chances for others to change a whole clip, or one frame and what's in his hands.
func _finish_clip(_poses: Array[Array], _clip: String) -> void:
	pass


func _place_more(_pose: Array, _clip: String, _share: float, _frame: int) -> void:
	pass


func _library_with(clip: String) -> Array:
	for library: Array in _libraries:
		if library[1].has_animation(clip):
			return library
	return []


func _library_pose(library: Array) -> Array:
	var turns := _turns(library)
	var skeleton: Skeleton3D = library[0]
	var hips := skeleton.find_bone(SAME.Hips[_libraries.find(library)])
	var moved := skeleton.get_bone_global_pose(hips).origin - skeleton.get_bone_global_rest(hips).origin
	var spots: Array[Vector3] = []
	var pose := []
	for i in _rest.size():
		var parent := _body.get_bone_parent(i)
		if parent < 0:
			spots.append(_rest[i] + moved * _rest[i].y / skeleton.get_bone_global_rest(hips).origin.y)
		else:
			spots.append(spots[parent] + turns[parent] * (_rest[i] - _rest[parent]))
		pose.append(Transform3D(turns[i], spots[i]) * Transform3D(Basis.IDENTITY, -_rest[i]))
	return pose


func _turns(library: Array) -> Array[Basis]:
	var which := _libraries.find(library)
	var skeleton: Skeleton3D = library[0]
	var turns: Array[Basis] = []
	for i in _rest.size():
		var name := _body.get_bone_name(i)
		var theirs := skeleton.find_bone(SAME[name][which])
		var now := skeleton.get_bone_global_pose(theirs).basis.orthonormalized()
		var turn := now * skeleton.get_bone_global_rest(theirs).basis.orthonormalized().inverse()
		if LIMBS.has(name):
			var next: String = LIMBS[name]
			var from := i if next else _body.get_bone_parent(i)
			var to := _body.find_bone(next) if next else i
			var ours := (_rest[to] - _rest[from]).normalized()
			turn *= Basis(Quaternion(ours, Vector3(signf(ours.x), 0, 0)))
		turns.append(turn)
	return turns


## Brings his left fist and the shield up between him and the enemy. Only when
## his sword arm crosses to the left does the shield swing out of its way.
func _guard(poses: Array[Array], kind: String) -> void:
	var chest := _body.find_bone("Chest")
	var hand := _body.find_bone("Hand_R")
	var opened: Array[float] = []
	var punched: Array[float] = []
	for pose in poses:
		var middle: Vector3 = pose[chest] * _rest[chest]
		var fist: Vector3 = pose[hand] * _rest[hand] - middle
		opened.append(0.0 if kind == "stab" else smoothstep(-0.30, 0.10, fist.x) * smoothstep(0.02, 0.22, fist.z))
	for i in poses.size():
		var share := float(i) / poses.size()
		punched.append(sin(PI * smoothstep(0.15, 0.75, share)) if kind == "shield" else 0.0)
	_guards.clear()
	for i in poses.size():
		var opening := 0.0
		for k in range(-SMOOTH, SMOOTH + 1):
			opening += opened[clampi(i + k, 0, poses.size() - 1)] / (2.0 * SMOOTH + 1.0)
		var pose := poses[i]
		var ahead: Vector3 = pose[chest].basis.z
		var turn := Basis(Vector3.UP, atan2(ahead.x, ahead.z) * (0.0 if kind == "stab" else 0.3) + 0.65 * opening)
		var grip := GRIP + Vector3(0.10 * opening, 0.02 * punched[i], 0.16 * punched[i] - 0.05 * opening)
		var target: Vector3 = pose[chest] * _rest[chest] + turn * grip
		if kind == "stab":
			target.y -= 0.05  # room for the sword over the rim
		target = _reach(pose, "L", target, Vector3(0.75, -0.6, -0.35))
		# Fingers close round the grip, or they'd poke through the board.
		_close_fist(pose, "L", 0.45)
		var lean := Basis(Vector3.RIGHT, -0.07 + 0.12 * punched[i])
		_guards.append(Transform3D(turn * lean, target))


## The model's hands are open: shorter and thicker, they look closed.
func _close_fist(pose: Array, side: String, share: float) -> void:
	var hand := _body.find_bone("Hand_" + side)
	var along := (_rest[hand] - _rest[_body.find_bone("LowerArm_" + side)]).normalized()
	var fist := Basis.from_scale(Vector3.ONE * 1.15) * _squash(along, share)
	pose[hand] = Transform3D(pose[hand].basis * fist, pose[hand] * _rest[hand]) * Transform3D(Basis.IDENTITY, -_rest[hand])


## Shortens things along one direction.
static func _squash(along: Vector3, share: float) -> Basis:
	var less := along * (share - 1.0)
	return Basis(Vector3.RIGHT + along.x * less, Vector3.UP + along.y * less, Vector3.BACK + along.z * less)


## Poses every frame of a blow; see STABS. His feet never leave the ground.
func _stab(poses: Array[Array], moments: Array) -> void:
	_blades.clear()
	for i in poses.size():
		var now := _moment(moments, i / FPS)
		var pose := poses[i]
		var turn := Basis(Vector3.UP, now[2]) * Basis(Vector3.RIGHT, now[3])
		_lean(pose, turn, Vector3(0, -0.12 * maxf(now[4], 0.0), now[4]))
		_reach(pose, "R", now[0] + Vector3(0, 0, now[4]), Vector3(-1.0, -0.35, -0.45))
		_close_fist(pose, "R", 0.55)
		_blades.append(now[1].normalized())


## While he shoves with the shield, the sword waits where the next stab starts.
func _keep_sword_high(poses: Array[Array]) -> void:
	var chest := _body.find_bone("Chest")
	_blades.clear()
	for pose in poses:
		var moved: Vector3 = pose[chest] * _rest[chest] - _rest[chest]
		_reach(pose, "R", OVER_RIM[0] + moved, Vector3(-1.0, -0.35, -0.45))
		_close_fist(pose, "R", 0.55)
		_blades.append(OVER_RIM[1].normalized())


## Shorter, lower steps from the same run.
func _shorten(poses: Array[Array], share: float) -> void:
	var hips := _bone("Hips")
	var level := 0.0
	for pose in poses:
		level += (pose[hips] * _rest[hips]).y / poses.size()
	for pose in poses:
		var middle: Vector3 = pose[hips] * _rest[hips]
		# Less bob, straighter legs and a straighter back go with the shorter steps.
		var upright := Basis(Vector3.RIGHT, -0.4 * (1.0 - share))
		var drop := Transform3D(upright, middle + Vector3(0, (level - middle.y + 0.09) * (1.0 - share), 0)) * Transform3D(Basis.IDENTITY, -middle)
		for side: String in ["L", "R"]:
			var foot := _bone("Foot_" + side)
			var at: Vector3 = pose[foot] * _rest[foot]
			var hip := _bone("UpperLeg_" + side)
			var knee := _bone("LowerLeg_" + side)
			var out: Vector3 = pose[knee] * _rest[knee] - (pose[hip] * _rest[hip] + at) / 2 + Vector3.BACK * 0.15
			var turn: Basis = pose[foot].basis
			at.z = middle.z + (at.z - middle.z) * share
			at.y = _rest[foot].y + (at.y - _rest[foot].y) * lerpf(share, 1.0, 0.3)
			_bend(pose, [hip, knee, foot], drop * (pose[hip] * _rest[hip]), at, out)
			turn = Basis(Quaternion(turn.orthonormalized()).slerp(Quaternion.IDENTITY, (1.0 - share) * 0.6))
			pose[foot] = Transform3D(turn, pose[foot] * _rest[foot]) * Transform3D(Basis.IDENTITY, -_rest[foot])
		for bone in _rest.size():
			var name := _body.get_bone_name(bone)
			if not (name.contains("Leg") or name.contains("Foot")):
				pose[bone] = drop * pose[bone]


## Running with it all: his shield flat against his side, where he carries it
## standing still, his other hand low. Both swing against his legs.
func _lade(poses: Array[Array]) -> void:
	_guards.clear()
	for pose in poses:
		var stride: float = (pose[_bone("Foot_R")] * _rest[_bone("Foot_R")]).z - (pose[_bone("Foot_L")] * _rest[_bone("Foot_L")]).z
		var chest: Vector3 = pose[_bone("Chest")] * _rest[_bone("Chest")]
		for side: String in ["L", "R"]:
			var swing := stride * (0.10 if side == "L" else -0.30)
			var out := 1.0 if side == "L" else -1.0
			var target: Vector3 = chest + _hands_home[side] + Vector3(0.03 * out, 0.07, 0.04 + swing)
			target = _reach(pose, side, target, Vector3(0.35 * out, 0.0, -1.0))
			_close_fist(pose, side, 0.55)
			if side == "L":
				var tilt := Basis(Vector3.RIGHT, 0.12 - 0.12 * stride)
				var home: Vector3 = _shield_home * _rest[_bone("Hand_L")]
				_guards.append(Transform3D(tilt, target) * Transform3D(Basis.IDENTITY, -home))


## Run out: bent over the shield he has set down, back heaving, his other hand on
## his knee or leaning on his javelin.
func _wind(poses: Array[Array], held: String) -> void:
	_guards.clear()
	_blades.clear()
	for i in poses.size():
		var pose := poses[i]
		var breath := sin(TAU * BREATHS * i / poses.size())
		_lean(pose, Basis(Vector3.RIGHT, 0.62 - 0.07 * breath), Vector3(0, -0.07 + 0.012 * breath, -0.09), 0.45)
		_reach(pose, "L", Vector3(0.24, 1.09, 0.44), Vector3(1.0, 0.1, -0.5))
		_close_fist(pose, "L", 0.55)
		_guards.append(Transform3D(Basis(Vector3.UP, 0.1) * Basis(Vector3.RIGHT, -0.10), Vector3(0.24, 0.55, 0.38)))
		var knee: Vector3 = pose[_bone("LowerLeg_R")] * _rest[_bone("LowerLeg_R")]
		var target := Vector3(-0.30, 1.16, 0.46) if held in ["pilum", "spear"] else knee + Vector3(-0.04, 0.16, 0.05)
		_reach(pose, "R", target, Vector3(-1.0, 0.2, -0.4))
		_close_fist(pose, "R", 0.55)
		_blades.append(Vector3(-0.35, -0.45, 1.0).normalized())


## Astride: thighs over the horse's sides, hands low and together on the reins.
func _sit(pose: Array) -> void:
	_straddle(pose)
	for side: String in ["L", "R"]:
		var out := 1.0 if side == "L" else -1.0
		_reach(pose, side, Vector3(0.07 * out, 1.13, 0.36), Vector3(0.8 * out, -0.7, -0.4))


func _straddle(pose: Array) -> void:
	var hips := _body.find_bone("Hips")
	for side: String in ["L", "R"]:
		var out := 1.0 if side == "L" else -1.0
		var thigh := _body.find_bone("UpperLeg_" + side)
		var shin := _body.find_bone("LowerLeg_" + side)
		var foot := _body.find_bone("Foot_" + side)
		_aim(pose, thigh, shin, pose[hips] * _rest[thigh], Vector3(0.62 * out, -0.55, 0.62))
		_aim(pose, shin, foot, pose[thigh] * _rest[shin], Vector3(-0.12 * out, -1.0, -0.22))
		pose[foot] = Transform3D(Basis(Vector3.UP, 0.25 * out), pose[shin] * _rest[foot]) * Transform3D(Basis.IDENTITY, -_rest[foot])


## Fills in the columns after the bones. `share`: how far through the clip.
func _place_gear(pose: Array, kind: String, held: String, share: float, frame: int) -> void:
	var hidden := Transform3D(Basis.from_scale(Vector3.ZERO), Vector3(0, 1, 0))
	var hand := _body.find_bone("Hand_R")
	if kind == "riding":
		_sit(pose)
	var fist: Transform3D = pose[hand]
	if held == "raised":
		_raise_arm(pose, share)
		fist = pose[hand]
	# In the resting pose his arm points down and out; `along` runs down it.
	var along := (_rest[hand] - _rest[_body.find_bone("LowerArm_R")]).normalized()
	var palm := fist * (_rest[hand] + along * 0.085)
	# The sword is modelled along +Y from the grip.
	var blade := fist.basis * Vector3(0, 0, 1)
	if kind == "own":  # at ease: his arm hangs and the point is near the ground
		blade = Vector3(-0.10, -0.80, 0.60)
	elif kind == "march":  # low, point forward
		blade = Vector3(0.05, 0.35, 1.0)
	elif held == "raised":
		blade = Vector3(-0.1, 1.0, 0.25)
	elif kind == "laden":  # low, point forward and a little out
		blade = Vector3(-0.12, 0.05, 1.0)
	elif kind in ["stab", "shield", "winded"]:
		blade = _blades[frame]
	pose.resize(_columns)
	pose[SWORD] = hidden
	pose[PILUM] = hidden
	pose[SHEATHED] = pose[_body.find_bone("Hips")]
	if held == "sword" or held == "raised":
		pose[SWORD] = Transform3D(_along(blade.normalized(), fist.basis * along), palm)
		pose[SHEATHED] = hidden
	elif held == "pilum" and kind == "own":
		pose[PILUM] = fist
	elif held == "pilum":  # level at his side, or stood on its butt
		var aim := Basis(Quaternion(SHAFT, Vector3(0.05, 0.12, 1).normalized() if kind == "laden" else Vector3(0.02, 1, -0.06).normalized()))
		pose[PILUM] = Transform3D(aim, palm) * Transform3D(Basis.IDENTITY, -(_rest[hand] + along * 0.085))
	elif held == "thrown" and share < 0.42:
		# Level over the shoulder, whatever the wrist does.
		var aim := Basis(Quaternion(SHAFT, Vector3(0, 0.18, 1).normalized()))
		pose[PILUM] = Transform3D(aim, palm) * Transform3D(Basis.IDENTITY, -(_rest[hand] + along * 0.085))
	match kind:
		"own":
			pose[SHIELD] = pose[_body.find_bone("LowerArm_L")]
		"laden":
			pose[SHIELD] = _guards[frame] * _shield_home
		"riding":
			pose[SHIELD] = hidden
			pose[SHEATHED] = hidden
		_:
			if kind == "dying":  # it falls flat beside him
				var left: Vector3 = pose[_body.find_bone("Hand_L")] * _rest[_body.find_bone("Hand_L")]
				var down := smoothstep(0.1, 0.6, share)
				var turn := Basis(Vector3.UP, 0.5 * down) * Basis(Vector3.RIGHT, -PI / 2 * down)
				pose[SHIELD] = _held_shield(Transform3D(turn, left.lerp(Vector3(0.75, 0.05, 0.15), down)))
			else:
				pose[SHIELD] = _held_shield(_guards[frame])


## The shield with its grip in a fist at `held`, facing the way `held` does.
func _held_shield(held: Transform3D) -> Transform3D:
	var faces := Basis(Vector3.UP, -PI / 2)  # from his left side to his front
	return held * Transform3D(faces, Vector3(0, 0, KNUCKLES)) * Transform3D(Basis.IDENTITY, -_board_home) * _shield_home


func _raise_arm(pose: Array, share: float) -> void:
	var up := Vector3(-0.35, 1.0, 0.15 + 0.35 * sin(share * TAU * 3.0)).normalized()
	var at: Vector3 = pose[_body.find_bone("Chest")] * _rest[_body.find_bone("UpperArm_R")]
	for name: String in ["UpperArm_R", "LowerArm_R", "Hand_R"]:
		var bone := _body.find_bone(name)
		var next := _body.find_bone(LIMBS[name]) if LIMBS[name] else bone
		var from := bone if LIMBS[name] else _body.get_bone_parent(bone)
		var turn := Basis(Quaternion((_rest[next] - _rest[from]).normalized(), up))
		pose[bone] = Transform3D(turn, at) * Transform3D(Basis.IDENTITY, -_rest[bone])
		at = pose[bone] * _rest[next]


# -- mesh ----------------------------------------------------------------------

const CELL := 256
const DYED := Color(0.52, 0.03, 0.03)  # the red that soldier.gdshader turns into the army's colour
const STUFF := {
	"Cloth_Crimson": Stuff.CLOTH, "Scutum_A": Stuff.BOARD, "Shield_Back": Stuff.BOARD_BACK,
	"Skin_2": Stuff.SKIN, "Face_A": Stuff.SKIN, "Hair_Dark_Brown": Stuff.HAIR, "Plate": Stuff.ARMOUR,
	"Skin_3": Stuff.SKIN, "Face_B": Stuff.SKIN, "Face_D": Stuff.SKIN, "Hair_Black": Stuff.HAIR,
	"Mail": Stuff.MAIL, "Cloth_Ochre": Stuff.CLOTH,
}
const PAINTED := ["Face_A", "Face_B", "Face_D", "Scutum_A"]  # everything else gets one flat colour
## How much of a material takes the team's colour, and how much it shines.
const TEAM_SHARE := {"Cloth_Crimson": 1.0, "Cloth_Ochre": 1.0, "Scutum_A": 1.0}
const SHINE := {"Plate": 1.0, "Bronze": 0.8, "Iron": 0.5, "Blade": 1.0, "Gilt": 0.8, "Silver": 0.8, "Mail": 0.5}
const MADE := ["Added", "Blade", "Hilt", "Shaft", "Point"]  # already as simple as can be

var _made_of: Array[String] = []  # each point's material


func _bake_mesh(model: SoldierModel, part: MeshInstance3D) -> void:
	var count := part.mesh.get_surface_count()
	var skin := Image.create(CELL * _grid, CELL * _grid, false, Image.FORMAT_RGB8)
	for s in count:
		_add_surface(part, s, skin)
	_add_sword(skin, count)
	_fill_cell(skin, _grid * _grid - 1, DYED)
	_add_crest(Part.CREST_LONG)
	_add_crest(Part.CREST_WIDE)
	_add_cloak()
	_add_more(skin, count + 2)
	model.skin = skin
	for most: int in _detail:
		model.meshes.append(_simplified(most))
	model.meshes.append(_blocky())


## For others to add things of their own. `cell`: the first free square.
func _add_more(_skin: Image, _cell: int) -> void:
	pass


func _fill_cell(skin: Image, cell: int, color: Color) -> void:
	skin.fill_rect(Rect2i(Vector2i(cell % _grid, cell / _grid) * CELL, Vector2i.ONE * CELL), color)


func _middle_of(cell: int) -> Vector2:
	return (Vector2(cell % _grid, cell / _grid) + Vector2(0.5, 0.5)) / _grid


func _add_surface(part: MeshInstance3D, s: int, skin: Image, into := -1) -> void:
	var arrays := part.mesh.surface_get_arrays(s)
	var paint: BaseMaterial3D = part.mesh.surface_get_material(s)
	var name := paint.resource_name
	var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var start := _points.size()
	var cell := Vector2i((s if into < 0 else into) % _grid, (s if into < 0 else into) / _grid) * CELL
	var uvs := PackedVector2Array()
	var low := Vector2.ZERO
	var span := Vector2.ONE
	if name in PAINTED:
		uvs = arrays[Mesh.ARRAY_TEX_UV]
		low = uvs[0]
		var high := uvs[0]
		for uv in uvs:
			low = low.min(uv)
			high = high.max(uv)
		span = high - low
	_paint_cell(skin, cell, paint, low, span, name in PAINTED)
	if name == "Cloth_Ochre":
		skin.fill_rect(Rect2i(cell, Vector2i.ONE * CELL), DYED)
	var left_out := {}
	for i in vertices.size():
		var rested := _rested(part, arrays, i)
		var point: Vector3 = rested[0]
		var normal: Vector3 = rested[1]
		var best: Vector4 = rested[2]
		var helmet := name in _helmets and _body.get_bone_name(int(best.x)) == "Head"
		if helmet:
			# The helmet's inside and outside get merged: light it as one dome.
			normal = point - (_rest[int(best.x)] + Vector3.UP * 0.03)
		elif name in ["Cloth_Ochre", "Mail"] and _body.get_bone_name(int(best.x)) in ["Hips", "UpperLeg_L", "UpperLeg_R"]:
			normal = Vector3(point.x, 0.03, point.z)  # so do a long coat's
		var held := _gear(name, int(best.x), point)
		if held == OMIT:
			left_out[start + i] = true
		elif held:
			best = Vector4(held, 1.0, held, 0.0)
		_made_of.append(name)
		_points.append(point)
		_normals.append(normal.normalized())
		_grips.append_array([best.x, best.y, best.z, best.w])
		var stuff: int = Stuff.METAL if helmet else STUFF.get(name, Stuff.PLAIN)
		_tags.append(_tag(Part.HELMET if helmet else Part.BODY, stuff))
		_looks.append(Vector2(TEAM_SHARE.get(name, 0.0), SHINE.get(name, 0.0)))
		var inside := (uvs[i] - low) / span if uvs else Vector2(0.5, 0.5)
		inside = inside.clamp(Vector2.ONE * 0.01, Vector2.ONE * 0.99)
		_uvs.append((Vector2(cell) + inside * CELL) / (CELL * float(_grid)))
	var faces: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
	for i in range(0, faces.size(), 3):
		if not (left_out.has(faces[i] + start) or left_out.has(faces[i + 1] + start) or left_out.has(faces[i + 2] + start)):
			_indices.append_array([faces[i] + start, faces[i + 1] + start, faces[i + 2] + start])


## The model has shield, javelin and sheathed sword fixed to his arms and hips.
func _gear(material: String, bone: int, point: Vector3) -> int:
	match _body.get_bone_name(bone):
		"LowerArm_L":
			if material in ["Bronze", "Shield_Back", "Scutum_A"]:
				return SHIELD
		"Hand_R":
			if material in ["Iron", "Wood_Shaft", "Wood_Dark"]:
				return PILUM
		"Hips":
			if point.x < -0.17 and (
				material in ["Leather_Brown", "Wood_Shaft", "Wood_Dark"]
				or (material == "Bronze" and (point.y > 1.05 or point.y < 0.6))
			):
				return SHEATHED
	return 0


func _paint_cell(skin: Image, cell: Vector2i, paint: BaseMaterial3D, low: Vector2, span: Vector2, painted: bool) -> void:
	var tint := paint.albedo_color
	var picture: Image
	if paint.albedo_texture:
		picture = paint.albedo_texture.get_image()
		if picture.is_compressed():
			picture.decompress()
		if not painted:  # its average
			picture.resize(1, 1, Image.INTERPOLATE_LANCZOS)
	for y in CELL:
		for x in CELL:
			var color := tint
			if picture:
				var uv := low + span * Vector2(x + 0.5, y + 0.5) / CELL
				var size := picture.get_size()
				var at := Vector2i(uv.posmod(1.0) * Vector2(size)).clampi(0, 1 << 20)
				at = at.min(size - Vector2i.ONE)
				var own := picture.get_pixelv(at).srgb_to_linear()
				color = (own * tint.srgb_to_linear()).linear_to_srgb()
			skin.set_pixel(cell.x + x, cell.y + y, color)


## A gladius: 50 cm of blade, 65 cm in all, grip at the origin.
func _add_sword(skin: Image, cell_index: int) -> void:
	var steel := cell_index
	var wood := cell_index + 1
	for pair: Array in [[steel, Color(0.70, 0.72, 0.74)], [wood, Color(0.36, 0.22, 0.12)]]:
		_fill_cell(skin, pair[0], pair[1])
	# Rings of a four-sided shape: [height, half width, half thickness]
	_add_rings([[0.08, 0.028, 0.006], [0.45, 0.026, 0.005], [0.58, 0.0, 0.0]], steel, 1.0)
	_add_rings([[0.055, 0.0, 0.0], [0.055, 0.045, 0.025], [0.08, 0.045, 0.025], [0.08, 0.0, 0.0]], wood, 0.0)
	_add_rings([[-0.05, 0.016, 0.014], [0.055, 0.016, 0.014]], wood, 0.0)
	_add_rings([[-0.09, 0.0, 0.0], [-0.07, 0.028, 0.026], [-0.045, 0.0, 0.0]], wood, 0.0)


## A brush of horsehair over the helmet: front to back for an optio, ear to
## ear for a centurion.
func _add_crest(part: int) -> void:
	var points := PackedVector3Array()
	var steps := 18
	for i in steps + 1:
		var angle := lerpf(-0.15, PI + 0.35, float(i) / steps) if part == Part.CREST_LONG else lerpf(0.05, PI - 0.05, float(i) / steps)
		var out := Vector3(0, sin(angle), cos(angle)) if part == Part.CREST_LONG else Vector3(cos(angle), sin(angle), 0)
		var side := Vector3.RIGHT if part == Part.CREST_LONG else Vector3.BACK
		var tall := 0.215 + 0.045 * sin(clampf(angle, 0.0, PI)) + 0.012 * (i % 2)  # ragged
		for row: Array in [[0.125, -0.014], [tall, -0.030], [tall, 0.030], [0.125, 0.014]]:
			points.append(_crown + out * row[0] + side * row[1])
	var faces := PackedInt32Array()
	for i in steps:
		for k in 3:
			var a := i * 4 + k
			faces.append_array([a, a + 1, a + 4, a + 1, a + 5, a + 4])
	_add_made(points, faces, part, "Head")


## A cloak down his back, from the shoulders to the calves.
func _add_cloak() -> void:
	var points := PackedVector3Array()
	const WIDE := 9
	const ROWS := 9
	for row in ROWS:
		var down := float(row) / (ROWS - 1)
		for i in WIDE:
			var across := (float(i) / (WIDE - 1) - 0.5) * 2.0
			var fold := 0.022 * down * cos(i * PI)
			var wrap := 0.15 * across * across * (1.0 - 0.6 * down)
			points.append(Vector3(
				across * lerpf(0.23, 0.36, down), lerpf(1.50, 0.50, down) - 0.03 * across * across,
				lerpf(-0.165, -0.30, down) + wrap + fold
			))
	_add_made(points, _sheet(points.size(), WIDE), Part.CLOAK, "Chest")


func _add_made(points: PackedVector3Array, faces: PackedInt32Array, part: int, bone_name: String) -> void:
	var uv := _middle_of(_grid * _grid - 1)
	var bone := _body.find_bone(bone_name)
	var hips := _body.find_bone("Hips")
	var grip := func(point: Vector3) -> Vector4:
		if part != Part.CLOAK:
			return Vector4(bone, 1, bone, 0)
		var high := smoothstep(0.95, 1.35, point.y)
		return Vector4(bone, high, hips, 1.0 - high) if high >= 0.5 else Vector4(hips, 1.0 - high, bone, high)
	_add_shape(points, faces, uv, Vector2(1, 0), _tag(part, Stuff.CLOTH, Vector2(1, 0)), grip)
	for i in points.size():
		_made_of.append("Added")


func _add_rings(rings: Array, cell: int, shine: float, column := SWORD, made_of := "") -> void:
	var uv := _middle_of(cell)
	for i in rings.size() - 1:
		for side in 4:
			var corners := []
			for step: Array in [[i, side], [i, side + 1], [i + 1, side + 1], [i + 1, side]]:
				var ring: Array = rings[step[0]]
				var angle: float = step[1] * PI / 2
				corners.append(Vector3(cos(angle) * ring[1], ring[0], sin(angle) * ring[2]))
			var normal: Vector3 = (corners[2] - corners[0]).cross(corners[1] - corners[3]).normalized()
			var middle: Vector3 = (corners[0] + corners[2]) / 2
			if normal.dot(Vector3(middle.x, 0, middle.z)) < 0:
				normal = -normal
			var start := _points.size()
			for corner: Vector3 in corners:
				_made_of.append(made_of if made_of else "Blade" if shine else "Hilt")
				_points.append(corner)
				_normals.append(normal)
				_uvs.append(uv)
				_looks.append(Vector2(0, shine))
				_tags.append(_tag(Part.BODY, Stuff.PLAIN))
				_grips.append_array([column, 1.0, column, 0.0])
			for face: Array in [[0, 1, 2], [0, 2, 3]]:
				var a: Vector3 = corners[face[0]]
				var b: Vector3 = corners[face[1]]
				var c: Vector3 = corners[face[2]]
				if (c - a).cross(b - a).dot(normal) < 0:  # Godot's front is clockwise
					face = [face[0], face[2], face[1]]
				_indices.append_array([start + face[0], start + face[1], start + face[2]])


## Merges points that share a small cube, a bone and a look. Finds, by halving,
## the cube size that leaves about `most` triangles.
func _simplified(most: int) -> ArrayMesh:
	var small := 0.001
	var large := 0.2
	var best := _merged(large)
	for attempt in 14:
		var size := (small + large) / 2
		var merged := _merged(size)
		if merged[Mesh.ARRAY_INDEX].size() / 3 > most:
			small = size
		else:
			large = size
			best = merged
	return _mesh(best)


## `wanted`: only these materials of only this column, or everything.
func _merged(size: float, column := -1, wanted := []) -> Array:
	var where := {}  # cube -> new index
	var moved := PackedInt32Array()
	var points: Array[Vector3] = []
	var normals: Array[Vector3] = []
	var totals: Array[int] = []
	var uvs := PackedVector2Array()
	var looks := PackedVector2Array()
	var tags := PackedColorArray()
	var grips := PackedFloat32Array()
	for i in _points.size():
		var bone := int(_grips[i * 4])
		if column >= 0 and (bone != column or not _made_of[i] in wanted):
			moved.append(-1)
			continue
		var cube := size * (1.4 if bone == SHIELD else 1.0)
		# A shield's front and back are closer together than the cubes are wide.
		var facing := _normals[i].round() if _made_of[i] in ["Shield_Back", "Scutum_A"] else Vector3.ZERO
		if bone < PILUM:
			cube *= FINENESS.get(_body.get_bone_name(bone), 1.0)
		elif bone != SHIELD:  # a shaft is thinner than any cube that suits a body
			cube = minf(size, 0.03)
		var key := [Vector3i((_points[i] / cube).round()), bone, _looks[i], Vector2i(_uvs[i] * _grid), facing, _tags[i]]
		if _made_of[i] in MADE:
			key = [i]
		if not where.has(key):
			where[key] = points.size()
			points.append(Vector3.ZERO)
			normals.append(Vector3.ZERO)
			totals.append(0)
			uvs.append(Vector2.ZERO)
			looks.append(_looks[i])
			tags.append(_tags[i])
			grips.append_array(_grips.slice(i * 4, i * 4 + 4))
		var at: int = where[key]
		points[at] += _points[i]
		normals[at] += _normals[i]
		uvs[at] += _uvs[i]
		totals[at] += 1
		moved.append(at)
	for i in points.size():
		points[i] /= totals[i]
		uvs[i] /= totals[i]
		normals[i] = normals[i].normalized() if normals[i].length() > 0.01 else Vector3.UP
	var indices := PackedInt32Array()
	var seen := {}
	for i in range(0, _indices.size(), 3):
		var a := moved[_indices[i]]
		var b := moved[_indices[i + 1]]
		var c := moved[_indices[i + 2]]
		if a < 0 or b < 0 or c < 0 or a == b or b == c or a == c:
			continue
		var low := mini(a, mini(b, c))
		var face := Vector3i(a, b, c) if low == a else Vector3i(b, c, a) if low == b else Vector3i(c, a, b)
		if not seen.has(face):
			seen[face] = true
			indices.append_array([a, b, c])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array(points)
	arrays[Mesh.ARRAY_NORMAL] = PackedVector3Array(normals)
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_TEX_UV2] = looks
	arrays[Mesh.ARRAY_COLOR] = tags
	arrays[Mesh.ARRAY_CUSTOM0] = grips
	arrays[Mesh.ARRAY_INDEX] = indices
	return arrays


func _blocky() -> ArrayMesh:
	var all := _merged(0.12, SHIELD, ["Scutum_A"])
	for name: String in _blocks:
		for material: String in _blocks[name]:
			var next: String = LIMBS.get(name, "")
			var along := Vector3.UP
			if name.begins_with("Foot"):
				along = Vector3.BACK
			elif next:
				along = (_rest[_body.find_bone(next)] - _rest[_body.find_bone(name)]).normalized()
			elif name.begins_with("Hand"):
				along = Vector3(signf(_rest[_body.find_bone(name)].x) * 0.64, -0.77, 0)
			_add_block(all, _body.find_bone(name), material, along, 6 if name in TRUNK else 4)
	_block_gear(all)
	return _mesh(all)


func _block_gear(all: Array) -> void:
	_add_block(all, PILUM, "Wood_Shaft", Vector3(0.6, 0.81, 0.07).normalized(), 3)
	_add_block(all, PILUM, "Iron", Vector3(0.6, 0.81, 0.07).normalized(), 3)
	_add_block(all, SWORD, "Blade", Vector3.UP, 3)


## A tapered tube round every point of one material on one bone.
func _add_block(all: Array, column: int, material: String, along: Vector3, sides: int) -> void:
	var picked := PackedInt32Array()
	for i in _points.size():
		var bone := int(_grips[i * 4])
		if material == "Cloth_Crimson" and column == 0 and _body.get_bone_name(mini(bone, 16)).begins_with("UpperLeg"):
			bone = 0  # his tunic hangs over his thighs
		if bone == column and _made_of[i] == material:
			picked.append(i)
	var round_top := 0.55 if material == "Plate" and _body.get_bone_name(mini(column, 16)) == "Head" else 1.0
	_add_tube(all, picked, column, along, sides, round_top)
