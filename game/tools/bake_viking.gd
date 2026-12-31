extends "res://tools/baker.gd"
## Builds art/soldiers/viking.res, the tribal warband's man:
##   godot --headless --path game --script res://tools/bake_viking.gd -- <art folder>
##
## "North Viking" by vinish.dev. He keeps his own bones and animations. The spear
## and how it's used are ours: every man has axe and spear, and army.gd shows one.

const OUT := "res://art/soldiers/viking.res"
const BODY := "viking/north-viking.glb"
const DETAIL := [6000, 1700]  # triangles; the far one is built from tubes
const CELL := 512
## His names for things -> ours. The game asks for these clips by name.
const CLIPS := {
	"idle": ["Idle"], "walk": ["Walk"], "run": ["Run"], "ready": ["Axe Idle"], "advance": ["Walk"],
	"charge": ["Run"], "slash": ["Axe Swing"], "bash": ["Axe Block"], "stagger": ["Hit"],
	"flee": ["Run"], "fall": ["Death", 0.25], "cheer": ["Victory"], "winded": ["Idle"],
	"spear_ready": ["Axe Idle"], "spear_high": ["Axe Idle", 1.9], "spear_low": ["Axe Idle", 2.0],
	"spear_charge": ["Run"], "spear_winded": ["Idle"],
}
const NAMES := {
	"Chest": "Spine2", "Head": "Head_2",
	"UpperArm_L": "LeftArm", "LowerArm_L": "LeftForeArm", "Hand_L": "LeftHand",
	"UpperArm_R": "RightArm", "LowerArm_R": "RightForeArm", "Hand_R": "RightHand",
	"UpperLeg_L": "LeftUpLeg", "LowerLeg_L": "LeftLeg", "Foot_L": "LeftFoot",
	"UpperLeg_R": "RightUpLeg", "LowerLeg_R": "RightLeg", "Foot_R": "RightFoot",
}
const BREATHS := 3  # while he's shown winded
## Which way the spear points when his arm just does what the animation says.
const POINTS := {
	"idle": Vector3(-0.03, 1, 0.05), "walk": Vector3(-0.05, 1, 0.22), "advance": Vector3(-0.05, 1, 0.22),
	"run": Vector3(-0.10, 0.12, 1), "charge": Vector3(-0.10, 0.12, 1), "flee": Vector3(-0.15, 0.02, 1),
	"cheer": Vector3(-0.1, 1, 0.1), "stagger": Vector3(-0.05, 0.4, 1), "bash": Vector3(-0.05, 0.35, 1),
	"spear_winded": Vector3(-0.02, 1, -0.05),
}
## His thrusts, in the same terms as the legionary's (see bake_soldier.gd).
const LOW := [Vector3(-0.27, 1.16, 0.10), Vector3(0.10, 0.10, 1.0), -0.25, 0.04, 0.0]
const THRUSTS := {
	"spear_ready": [[0.0] + LOW, [3.0] + LOW],
	"spear_charge": [[0.0] + LOW, [1.0] + LOW],
	"spear_low": [  # from the hip, under or past the shield
		[0.0] + LOW,
		[0.28, Vector3(-0.32, 1.10, -0.20), Vector3(0.12, 0.10, 1.0), -0.55, -0.02, -0.06],
		[0.42, Vector3(-0.10, 1.24, 0.50), Vector3(0.05, 0.06, 1.0), 0.40, 0.16, 0.16],
		[0.52, Vector3(-0.10, 1.24, 0.50), Vector3(0.05, 0.05, 1.0), 0.40, 0.16, 0.16],
		[1.0] + LOW,
	],
	"spear_high": [  # overhand, down over the rim
		[0.0] + LOW,
		[0.36, Vector3(-0.32, 1.74, -0.16), Vector3(0.10, -0.08, 1.0), -0.45, -0.06, -0.05],
		[0.50, Vector3(-0.12, 1.66, 0.44), Vector3(0.04, -0.20, 1.0), 0.38, 0.14, 0.14],
		[0.60, Vector3(-0.12, 1.65, 0.44), Vector3(0.04, -0.22, 1.0), 0.38, 0.14, 0.14],
		[1.1] + LOW,
	],
}
const BUTT := 0.88  # metres of shaft behind his hand
const TIP := 1.22
## The far one: [mesh, bone, the bones whose points it takes, sides].
const TUBES := [
	["Tunic", "Spine1", ["Hips", "Spine", "Spine1", "Spine2", "Neck", "LeftShoulder", "RightShoulder", "LeftUpLeg", "RightUpLeg"], 7],
	["FurCollar", "Spine2", [], 7], ["Head", "Head_2", [], 6], ["Helmet", "Head_2", [], 6], ["Hair", "Head_2", [], 4],
	["Tunic", "LeftArm", ["LeftArm"], 4], ["Tunic", "RightArm", ["RightArm"], 4],
	["Bracer_L", "LeftForeArm", [], 4], ["Bracer_R", "RightForeArm", [], 4],
	["Arm_L", "LeftHand", [], 4], ["Arm_R", "RightHand", [], 4],
	["Trousers", "LeftUpLeg", ["LeftUpLeg"], 5], ["Trousers", "RightUpLeg", ["RightUpLeg"], 5],
	["Trousers", "LeftLeg", ["LeftLeg"], 4], ["Trousers", "RightLeg", ["RightLeg"], 4],
	["Boot_L", "LeftLeg", ["LeftLeg"], 4], ["Boot_R", "RightLeg", ["RightLeg"], 4],
	["Boot_L", "LeftFoot", ["LeftFoot", "LeftToeBase"], 4], ["Boot_R", "RightFoot", ["RightFoot", "RightToeBase"], 4],
]
const SKINS := ["Skin", "Outfit", "Gear", "Hair"]  # each a quarter of the picture
## Mesh -> [share of the triangles, part, stuff, dye share, shine]
const PIECES := {
	"Head": [1.0, Part.BODY, Stuff.SKIN, 0.0, 0.0], "Arm_L": [0.25, Part.BODY, Stuff.SKIN, 0.0, 0.0],
	"Arm_R": [0.25, Part.BODY, Stuff.SKIN, 0.0, 0.0], "Tunic": [1.25, Part.BODY, Stuff.CLOTH, 1.0, 0.35],
	"Trousers": [0.5, Part.BODY, Stuff.LEGS, 0.0, 0.0], "FurCollar": [0.55, Part.FUR, Stuff.PLAIN, 0.0, 0.0],
	"Bracer_L": [0.12, Part.BODY, Stuff.PLAIN, 0.0, 0.1], "Bracer_R": [0.12, Part.BODY, Stuff.PLAIN, 0.0, 0.1],
	"Belt": [0.15, Part.BODY, Stuff.PLAIN, 0.0, 0.2], "Boot_L": [0.28, Part.BODY, Stuff.PLAIN, 0.0, 0.0],
	"Boot_R": [0.28, Part.BODY, Stuff.PLAIN, 0.0, 0.0], "Helmet": [0.5, Part.HELMET, Stuff.METAL, 0.0, 0.7],
	"Axe": [0.3, Part.AXE, Stuff.PLAIN, 0.0, 0.4], "Shield": [0.4, Part.BODY, Stuff.BOARD, 1.0, 0.1],
	"Hair": [0.7, Part.BODY, Stuff.HAIR, 0.0, 0.0],
}


var _made := {}  # mesh -> its entry in the pieces
var _spear := 0  # its column in the poses, after his own bones


func _initialize() -> void:
	await process_frame  # animations only play once the tree is running
	var body := _open_body(BODY)
	_names = NAMES
	_keeps_twist = true
	_spear = _body.get_bone_count()
	var model := SoldierModel.new()
	_bake_own_poses(model, CLIPS)
	model.skin = Image.create_empty(CELL * 2, CELL * 2, false, Image.FORMAT_RGB8)
	var pieces := []
	for part: MeshInstance3D in body.find_children("*", "MeshInstance3D", true, false):
		if PIECES.has(String(part.name)):
			var from := _indices.size()
			_add_part(part, PIECES[String(part.name)], model.skin)
			pieces.append([from, _indices.size(), PIECES[String(part.name)][0]])
			_made[String(part.name)] = pieces[-1]
	var from := _indices.size()
	_add_spear()
	_made["Spear"] = [from, _indices.size(), 0.25]
	pieces.append(_made["Spear"])
	for most: int in DETAIL:
		model.meshes.append(_thinned(pieces, most))
	model.meshes.append(_far())
	_save(model, OUT)
	quit()


func _posed(_model: SoldierModel, pose: Array, clip: String, share: float) -> void:
	var points: Vector3 = POINTS.get(clip, Vector3(-0.1, 0.3, 1))
	if THRUSTS.has(clip):
		var moments: Array = THRUSTS[clip]
		var now := _moment(moments, share * moments[-1][0])
		_lean(pose, Basis(Vector3.UP, now[2]) * Basis(Vector3.RIGHT, now[3]), Vector3(0, -0.12 * maxf(now[4], 0.0), now[4]))
		var bob: float = (pose[_bone("Chest")] * _rest[_bone("Chest")]).y - _rest[_bone("Chest")].y if clip == "spear_charge" else 0.0
		_reach(pose, "R", now[0] + Vector3(0, bob, now[4]), Vector3(-1.0, -0.5, -0.6))
		points = now[1]
	elif clip.ends_with("winded"):
		_wind(pose, sin(TAU * BREATHS * share), clip == "spear_winded")
	elif clip == "fall":  # it goes down with him and ends flat on the ground
		points = points.lerp(Vector3(-0.5, 0.0, 1), smoothstep(0.1, 0.6, share))
	points = points.normalized()
	var hand := pose[_bone("Hand_R")] as Transform3D
	var palm: Vector3 = hand * ((_rest[_body.find_bone("RightHandMiddle2")] + _rest[_body.find_bone("RightHandThumb3")]) / 2)
	if points.y > 0.95 and clip != "cheer":  # upright: its butt is on or near the ground
		palm.y = BUTT * points.y + (0.0 if clip.contains("idle") or clip.contains("winded") else 0.12)
	elif clip == "fall":
		palm.y = lerpf(palm.y, 0.04, smoothstep(0.3, 0.8, share))
	pose.append(Transform3D(_along(points, Vector3.RIGHT if absf(points.x) < 0.9 else Vector3.UP), palm))


## Out of breath: bent over, hands on his thighs, or both weight and one hand on
## the spear.
func _wind(pose: Array, breath: float, leans: bool) -> void:
	_lean(pose, Basis(Vector3.RIGHT, 0.60 - 0.07 * breath), Vector3(0, -0.07 + 0.012 * breath, -0.09), 0.45)
	for side: String in ["L", "R"]:
		var out := 1.0 if side == "L" else -1.0
		var target: Vector3 = pose[_bone("LowerLeg_" + side)] * _rest[_bone("LowerLeg_" + side)] + Vector3(0.05 * out, 0.17, 0.05)
		if leans and side == "R":
			target = Vector3(-0.24, 1.22, 0.46)
		_reach(pose, side, target, Vector3(out, 0.2, -0.4))


## An ash shaft and a leaf-shaped iron head, along +Y with his hand at the origin.
func _add_spear() -> void:
	var axe: Array = _made["Axe"]
	var low := _indices[axe[0]]
	var far := low  # the axe's painted wood and iron are at its two ends
	var hand := _rest[_body.find_bone("RightHandMiddle2")]
	for k in range(axe[0], axe[1]):
		if _points[_indices[k]].distance_to(hand) < _points[low].distance_to(hand):
			low = _indices[k]
		if _points[_indices[k]].distance_to(hand) > _points[far].distance_to(hand):
			far = _indices[k]
	_add_length([[-BUTT, 0.013, 0.013], [TIP - 0.20, 0.013, 0.013]], _uvs[low], 0.1)
	_add_length([[TIP - 0.26, 0.018, 0.018], [TIP - 0.14, 0.034, 0.008], [TIP, 0.001, 0.001]], _uvs[far], 0.6)


## Rings of a four-sided shape: [height, half width, half thickness].
func _add_length(rings: Array, uv: Vector2, shine: float) -> void:
	var points := PackedVector3Array()
	var faces := PackedInt32Array()
	for ring: Array in rings:
		for way: Vector2 in [Vector2(1, 0), Vector2(0, 1), Vector2(-1, 0), Vector2(0, -1)]:
			points.append(Vector3(way.x * ring[1], ring[0], way.y * ring[2]))
	for i in rings.size() - 1:
		for side in 4:
			var a := i * 4 + side
			var b := i * 4 + (side + 1) % 4
			faces.append_array([a, b, a + 4, b, b + 4, a + 4])
	var column := _spear
	_add_shape(points, faces, uv, Vector2(0, shine), _tag(Part.SPEAR, Stuff.PLAIN),
		func(_point: Vector3) -> Vector4: return Vector4(column, 1, column, 0))


func _add_part(part: MeshInstance3D, piece: Array, skin: Image) -> void:
	var arrays := part.mesh.surface_get_arrays(0)
	var paint: BaseMaterial3D = part.mesh.surface_get_material(0)
	var quarter := SKINS.find(paint.resource_name)
	var corner := Vector2i(quarter % 2, quarter / 2)
	var picture := paint.albedo_texture.get_image()
	if picture.is_compressed():
		picture.decompress()
	picture.convert(Image.FORMAT_RGB8)
	picture.resize(CELL, CELL, Image.INTERPOLATE_LANCZOS)
	skin.blit_rect(picture, Rect2i(0, 0, CELL, CELL), corner * CELL)
	var start := _points.size()
	var is_shield: bool = piece[2] == Stuff.BOARD
	var flat := AABB()  # the shield as it was modelled: a disc lying in x and z
	if is_shield:
		flat = part.mesh.get_aabb()
	for i in arrays[Mesh.ARRAY_VERTEX].size():
		var rested := _rested(part, arrays, i)
		_points.append(rested[0])
		_normals.append(rested[1])
		var uv: Vector2 = arrays[Mesh.ARRAY_TEX_UV][i]
		_uvs.append((Vector2(corner) + uv.clampf(0.002, 0.998)) / 2.0)
		var stuff: int = piece[2]
		var across := Vector2.ZERO
		if is_shield:
			var own: Vector3 = (arrays[Mesh.ARRAY_VERTEX][i] - flat.position) / flat.size
			across = Vector2(own.x, own.z)
			if arrays[Mesh.ARRAY_NORMAL][i].y < 0.3 or across.distance_to(Vector2(0.5, 0.5)) > 0.485:
				stuff = Stuff.PLAIN
		_looks.append(Vector2(piece[3] if stuff != Stuff.PLAIN else 0.0, piece[4]))
		_tags.append(_tag(piece[1], stuff, across))
		_grips.append_array([rested[2].x, rested[2].y, rested[2].z, rested[2].w])
	for index: int in arrays[Mesh.ARRAY_INDEX]:
		_indices.append(index + start)


func _far() -> ArrayMesh:
	var gear := [_made["Shield"].duplicate(), _made["Axe"].duplicate(), _made["Spear"].duplicate()]
	gear[0][2] = 0.6
	gear[1][2] = 0.4
	gear[2][2] = 0.3
	var all := _thinned_arrays(gear, 116)
	for tube: Array in TUBES:
		var piece: Array = _made[tube[0]]
		var picked := {}
		for k in range(piece[0], piece[1]):
			var i := _indices[k]
			if tube[2].is_empty() or _body.get_bone_name(int(_grips[i * 4])) in tube[2]:
				picked[i] = true
		var along := Vector3.BACK if String(tube[1]).ends_with("Foot") else Vector3.UP
		_add_tube(all, PackedInt32Array(picked.keys()), _body.find_bone(tube[1]), along, tube[3], 0.4 if tube[0] == "Helmet" else 1.0)
	return _mesh(all)
