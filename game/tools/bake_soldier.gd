extends SceneTree
## Builds art/soldiers/legionary.res. Only needed again if this file changes:
##   godot --headless --path game --script res://tools/bake_soldier.gd -- <art folder>
##
## Body: "Roman Legionary" by vinish.dev. Fighting and dying: Quaternius'
## Universal Animation Library 1 and 2. The two have different skeletons, so
## each bone copies how far the library's bone has turned from its rest pose.

const OUT := "res://art/soldiers/legionary.res"
const BODY := "legionary/roman-legionary.glb"
const LIBRARIES := [
	"quaternius/one/Animation Library[Standard]/Godot/AnimationLibrary_Godot_Standard.glb",
	"quaternius/two/Universal Animation Library 2 [Standard]/Unreal-Godot/UAL2_Standard.glb",
]
const FPS := 30.0
const DETAIL := [6000, 1800]  # triangles; the far one is built from blocks
## The far soldier: each of these becomes one tapered block. Bone -> materials.
const BLOCKS := {
	"Hips": ["Cloth_Crimson", "Plate"], "Spine": ["Plate"], "Chest": ["Plate"], "Head": ["Plate", "Face_A"],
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
const LEFT_ARM := ["UpperArm_L", "LowerArm_L", "Hand_L"]
## Extra "bones" after the real ones, for what he carries.
enum { PILUM = 17, SWORD, SHEATHED, SHIELD, COLUMNS }

## name -> where from, which source clips, what's in his right hand.
## "own" clips are the body's; the rest are the libraries'. A number trims the end.
const CLIPS := {
	"idle": ["own", ["Idle"], "pilum"],
	"walk": ["own", ["Walk"], "pilum"],
	"run": ["own", ["Run"], "pilum"],
	"ready": ["guard", ["Idle_Shield_Loop"], "sword"],
	"advance": ["own", ["Walk"], "sword"],
	"charge": ["own", ["Run"], "sword"],
	"throw": ["guard", ["OverhandThrow"], "thrown"],
	"slash": ["guard", ["Sword_Regular_A", "Sword_Regular_A_Rec"], "sword"],
	"backhand": ["guard", ["Sword_Regular_B", "Sword_Regular_B_Rec"], "sword"],
	"hack": ["guard", ["Sword_Attack"], "sword"],
	"bash": ["shield", ["Shield_OneShot"], "sword"],
	"stagger": ["guard", ["Hit_Knockback"], "sword"],
	"flee": ["bare", ["Sprint_Loop"], ""],
	"fall": ["dying", ["Death01"], ""],
	"cheer": ["guard", ["Idle_Shield_Loop"], "raised"],
}

var _body: Skeleton3D
var _body_player: AnimationPlayer
var _rest: Array[Vector3] = []
var _libraries := []  # [skeleton, player]
var _shield_home: Transform3D  # how he carries it standing still
var _hand_home: Vector3


func _initialize() -> void:
	await process_frame  # animations only play once the tree is running
	var art: String = OS.get_cmdline_user_args()[0]
	var body := _open(art.path_join(BODY))
	_body = body.find_children("*", "Skeleton3D", true, false)[0]
	_body_player = body.find_children("*", "AnimationPlayer", true, false)[0]
	for i in _body.get_bone_count():
		_rest.append(_body.get_bone_global_rest(i).origin)
	for path: String in LIBRARIES:
		var library := _open(art.path_join(path))
		_libraries.append([
			library.find_children("*", "Skeleton3D", true, false)[0],
			library.find_children("*", "AnimationPlayer", true, false)[0],
		])
	var model := SoldierModel.new()
	_bake_poses(model)
	_bake_mesh(model, body.find_children("*", "MeshInstance3D", true, false)[0])
	print("Saved: ", error_string(ResourceSaver.save(model, OUT, ResourceSaver.FLAG_COMPRESS)))
	quit()


func _open(path: String) -> Node:
	var file := GLTFDocument.new()
	var state := GLTFState.new()
	if file.append_from_file(path, state) != OK:
		push_error("Can't read " + path)
	var scene := file.generate_scene(state)
	root.add_child(scene)
	return scene


# -- poses ---------------------------------------------------------------------


func _bake_poses(model: SoldierModel) -> void:
	_body_player.play("Idle")
	_body_player.seek(0.0, true)
	_shield_home = _own_pose()[_body.find_bone("LowerArm_L")]
	_hand_home = _shield_home * _rest[_body.find_bone("Hand_L")]
	var rows := 0
	var all := PackedFloat32Array()
	for clip: String in CLIPS:
		var kind: String = CLIPS[clip][0]
		var held: String = CLIPS[clip][2]
		var poses: Array[Array] = []
		for source: String in CLIPS[clip][1]:
			var library := _library_with(source)
			var player: AnimationPlayer = _body_player if kind == "own" else library[1]
			var length := player.get_animation(source).length
			player.play(source)
			for frame in maxi(2, int(length * FPS)):
				player.seek(minf(frame / FPS, length - 0.001), true)
				poses.append(_own_pose() if kind == "own" else _library_pose(library, kind, frame / FPS))
		for i in poses.size():
			_place_gear(poses[i], kind, held, float(i) / poses.size())
			for t: Transform3D in poses[i]:
				var b := t.basis
				all.append_array([
					b.x.x, b.y.x, b.z.x, t.origin.x, b.x.y, b.y.y, b.z.y, t.origin.y,
					b.x.z, b.y.z, b.z.z, t.origin.z,
				])
		model.clips[clip] = [rows, poses.size()]
		rows += poses.size()
	model.poses = Image.create_from_data(
		COLUMNS * 3, rows, false, Image.FORMAT_RGBAF, all.to_byte_array()
	)
	print(rows, " frames")


func _library_with(clip: String) -> Array:
	for library: Array in _libraries:
		if library[1].has_animation(clip):
			return library
	return []


## Each entry moves a point from the resting body to the posed one.
func _own_pose() -> Array:
	var pose := []
	for i in _rest.size():
		pose.append(_body.get_bone_global_pose(i) * Transform3D(Basis.IDENTITY, -_rest[i]))
	return pose


func _library_pose(library: Array, kind: String, time: float) -> Array:
	var turns := _turns(library)
	if kind != "bare" and kind != "dying" and kind != "shield":
		# Whatever the sword arm does, the shield arm keeps its guard.
		var guard: Array = _libraries[1]
		var player: AnimationPlayer = guard[1]
		var was := player.current_animation
		var at := player.current_animation_position if was else 0.0
		player.play("Idle_Shield_Loop")
		player.seek(fmod(time, 2.4), true)
		var guarding := _turns(guard)
		if was:
			player.play(was)
			player.seek(at, true)
		var chest := _body.find_bone("Chest")
		for name: String in LEFT_ARM:
			var bone := _body.find_bone(name)
			turns[bone] = turns[chest] * guarding[chest].inverse() * guarding[bone]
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


## Fills in the columns after the bones. `share`: how far through the clip.
func _place_gear(pose: Array, kind: String, held: String, share: float) -> void:
	var hidden := Transform3D(Basis.from_scale(Vector3.ZERO), Vector3(0, 1, 0))
	var hand := _body.find_bone("Hand_R")
	var fist: Transform3D = pose[hand]
	if held == "raised":
		_raise_arm(pose, share)
		fist = pose[hand]
	# In the resting pose his arm points down and out; `along` runs down it.
	var along := (_rest[hand] - _rest[_body.find_bone("LowerArm_R")]).normalized()
	var palm := fist * (_rest[hand] + along * 0.085)
	# The sword is modelled along +Y from the grip.
	var blade := fist.basis * Vector3(0, 0, 1)
	if kind == "own":  # a hanging arm carries it low, point forward
		blade = Vector3(0.05, 0.35, 1.0)
	elif held == "raised":
		blade = Vector3(-0.1, 1.0, 0.25)
	pose.resize(COLUMNS)
	pose[SWORD] = hidden
	pose[PILUM] = hidden
	pose[SHEATHED] = pose[_body.find_bone("Hips")]
	if held == "sword" or held == "raised":
		pose[SWORD] = Transform3D(_along(blade.normalized(), fist.basis * along), palm)
		pose[SHEATHED] = hidden
	elif held == "pilum":
		pose[PILUM] = fist
	elif held == "thrown" and share < 0.42:
		# Level over the shoulder, whatever the wrist does.
		var shaft := Vector3(0.6, 0.81, 0.07).normalized()
		var aim := Basis(Quaternion(shaft, Vector3(0, 0.18, 1).normalized()))
		pose[PILUM] = Transform3D(aim, palm) * Transform3D(Basis.IDENTITY, -(_rest[hand] + along * 0.085))
	match kind:
		"own":
			pose[SHIELD] = pose[_body.find_bone("LowerArm_L")]
		"bare":
			pose[SHIELD] = hidden  # men who run throw it away
			pose[SHEATHED] = hidden
		_:
			# Upright and facing forward, pushed around by the left hand.
			var left: Vector3 = pose[_body.find_bone("Hand_L")] * _rest[_body.find_bone("Hand_L")]
			var chest: Basis = pose[_body.find_bone("Chest")].basis
			var facing := atan2(chest.z.x, chest.z.z) * 0.5
			var turn := Basis(Vector3.UP, facing)
			if kind == "dying":  # it falls flat beside him
				var down := smoothstep(0.1, 0.6, share)
				turn = Basis(Vector3.UP, 0.5 * down) * Basis(Vector3.RIGHT, -PI / 2 * down)
				left = left.lerp(Vector3(0.75, 0.1, 0.15), down)
			pose[SHIELD] = Transform3D(turn, left) * Transform3D(Basis.IDENTITY, -_hand_home) * _shield_home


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


func _along(y: Vector3, hint: Vector3) -> Basis:
	var x := y.cross(hint).normalized()
	return Basis(x, y, x.cross(y))


# -- mesh ----------------------------------------------------------------------

const CELL := 256
const PAINTED := ["Face_A", "Scutum_A"]  # everything else gets one flat colour
## How much of a material takes the team's colour, and how much it shines.
const TEAM_SHARE := {"Cloth_Crimson": 1.0, "Scutum_A": 0.95}  # not 1: the shader knows a shield by it
const SHINE := {"Plate": 1.0, "Bronze": 0.8, "Iron": 0.5, "Blade": 1.0}

var _points := PackedVector3Array()
var _normals := PackedVector3Array()
var _uvs := PackedVector2Array()
var _looks := PackedVector2Array()  # team share, shine
var _grips := PackedFloat32Array()  # bone, weight, bone, weight
var _made_of: Array[String] = []  # each point's material
var _indices := PackedInt32Array()


func _bake_mesh(model: SoldierModel, part: MeshInstance3D) -> void:
	var count := part.mesh.get_surface_count()
	var skin := Image.create(CELL * 4, CELL * 4, false, Image.FORMAT_RGB8)
	for s in count:
		_add_surface(part, s, skin)
	_add_sword(skin, count)
	model.skin = skin
	for most: int in DETAIL:
		model.meshes.append(_simplified(most))
	model.meshes.append(_blocky())
	for mesh in model.meshes:
		print(mesh.surface_get_array_index_len(0) / 3, " triangles")


func _add_surface(part: MeshInstance3D, s: int, skin: Image) -> void:
	var arrays := part.mesh.surface_get_arrays(s)
	var paint: BaseMaterial3D = part.mesh.surface_get_material(s)
	var name := paint.resource_name
	var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
	var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
	var each := bones.size() / vertices.size()
	var start := _points.size()
	var cell := Vector2i(s % 4, s / 4) * CELL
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
	for i in vertices.size():
		var point := Vector3.ZERO
		var normal := Vector3.ZERO
		var best := Vector4.ZERO
		for k in each:
			var weight := weights[i * each + k]
			if weight <= 0.0:
				continue
			var bone := part.skin.get_bind_bone(bones[i * each + k])
			if part.skin.get_bind_name(bones[i * each + k]):
				bone = _body.find_bone(part.skin.get_bind_name(bones[i * each + k]))
			var placed := _body.get_bone_global_rest(bone) * part.skin.get_bind_pose(bones[i * each + k])
			point += weight * (placed * vertices[i])
			normal += weight * (placed.basis.inverse().transposed() * arrays[Mesh.ARRAY_NORMAL][i])
			if weight > best.y:
				best = Vector4(bone, weight, best.x, best.y)
			elif weight > best.w:
				best = Vector4(best.x, best.y, bone, weight)
		if name in ["Plate", "Bronze"] and _body.get_bone_name(int(best.x)) == "Head":
			# The helmet's inside and outside get merged: light it as one dome.
			normal = point - (_rest[int(best.x)] + Vector3.UP * 0.03)
		var total := best.y + best.w
		best = Vector4(best.x, best.y / total, best.z, best.w / total)
		var held := _gear(name, int(best.x), point)
		if held:
			best = Vector4(held, 1.0, held, 0.0)
		_made_of.append(name)
		_points.append(point)
		_normals.append(normal.normalized())
		_grips.append_array([best.x, best.y, best.z, best.w])
		_looks.append(Vector2(TEAM_SHARE.get(name, 0.0), SHINE.get(name, 0.0)))
		var inside := (uvs[i] - low) / span if uvs else Vector2(0.5, 0.5)
		inside = inside.clamp(Vector2.ONE * 0.01, Vector2.ONE * 0.99)
		_uvs.append((Vector2(cell) + inside * CELL) / (CELL * 4.0))
	for index: int in arrays[Mesh.ARRAY_INDEX]:
		_indices.append(index + start)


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
		skin.fill_rect(Rect2i(Vector2i(pair[0] % 4, pair[0] / 4) * CELL, Vector2i.ONE * CELL), pair[1])
	# Rings of a four-sided shape: [height, half width, half thickness]
	_add_rings([[0.08, 0.028, 0.006], [0.45, 0.026, 0.005], [0.58, 0.0, 0.0]], steel, 1.0)
	_add_rings([[0.055, 0.0, 0.0], [0.055, 0.045, 0.025], [0.08, 0.045, 0.025], [0.08, 0.0, 0.0]], wood, 0.0)
	_add_rings([[-0.05, 0.016, 0.014], [0.055, 0.016, 0.014]], wood, 0.0)
	_add_rings([[-0.09, 0.0, 0.0], [-0.07, 0.028, 0.026], [-0.045, 0.0, 0.0]], wood, 0.0)


func _add_rings(rings: Array, cell: int, shine: float) -> void:
	var uv := (Vector2(cell % 4, cell / 4) + Vector2(0.5, 0.5)) / 4.0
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
				_made_of.append("Blade" if shine else "Hilt")
				_points.append(corner)
				_normals.append(normal)
				_uvs.append(uv)
				_looks.append(Vector2(0, shine))
				_grips.append_array([SWORD, 1.0, SWORD, 0.0])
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


func _mesh(arrays: Array) -> ArrayMesh:
	var mesh := ArrayMesh.new()
	var layout := Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, layout)
	return mesh


## `wanted`: only these materials of only this column, or everything.
func _merged(size: float, column := -1, wanted := []) -> Array:
	var where := {}  # cube -> new index
	var moved := PackedInt32Array()
	var points: Array[Vector3] = []
	var normals: Array[Vector3] = []
	var totals: Array[int] = []
	var uvs := PackedVector2Array()
	var looks := PackedVector2Array()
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
		var key := [Vector3i((_points[i] / cube).round()), bone, _looks[i], Vector2i(_uvs[i] * 4.0), facing]
		if bone == SWORD:
			key = [i]
		if not where.has(key):
			where[key] = points.size()
			points.append(Vector3.ZERO)
			normals.append(Vector3.ZERO)
			totals.append(0)
			uvs.append(Vector2.ZERO)
			looks.append(_looks[i])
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
	arrays[Mesh.ARRAY_CUSTOM0] = grips
	arrays[Mesh.ARRAY_INDEX] = indices
	return arrays


func _blocky() -> ArrayMesh:
	var all := _merged(0.12, SHIELD, ["Scutum_A"])
	for name: String in BLOCKS:
		for material: String in BLOCKS[name]:
			var next: String = LIMBS.get(name, "")
			var along := Vector3.UP
			if name.begins_with("Foot"):
				along = Vector3.BACK
			elif next:
				along = (_rest[_body.find_bone(next)] - _rest[_body.find_bone(name)]).normalized()
			elif name.begins_with("Hand"):
				along = Vector3(signf(_rest[_body.find_bone(name)].x) * 0.64, -0.77, 0)
			_add_block(all, _body.find_bone(name), material, along, 6 if name in TRUNK else 4)
	_add_block(all, PILUM, "Wood_Shaft", Vector3(0.6, 0.81, 0.07).normalized(), 3)
	_add_block(all, PILUM, "Iron", Vector3(0.6, 0.81, 0.07).normalized(), 3)
	_add_block(all, SWORD, "Blade", Vector3.UP, 3)
	return _mesh(all)


## A tapered tube round every point of one material on one bone.
func _add_block(all: Array, column: int, material: String, along: Vector3, sides: int) -> void:
	var picked := PackedInt32Array()
	var low := INF
	var high := -INF
	for i in _points.size():
		var bone := int(_grips[i * 4])
		if material == "Cloth_Crimson" and column == 0 and _body.get_bone_name(mini(bone, 16)).begins_with("UpperLeg"):
			bone = 0  # his tunic hangs over his thighs
		if bone == column and _made_of[i] == material:
			picked.append(i)
			low = minf(low, _points[i].dot(along))
			high = maxf(high, _points[i].dot(along))
	var u := along.cross(Vector3.BACK if absf(along.z) < 0.9 else Vector3.UP).normalized()
	var v := u.cross(along)
	var uv := (Vector2(Vector2i(_uvs[picked[0]] * 4.0)) + Vector2.ONE * 0.5) / 4.0
	var start: int = all[Mesh.ARRAY_VERTEX].size()
	for end in 2:
		var least := Vector2.INF
		var most := -Vector2.INF
		for i in picked:
			var share := (_points[i].dot(along) - low) / (high - low)
			if absf(share - end) < 0.4:
				var flat := Vector2(_points[i].dot(u), _points[i].dot(v))
				least = least.min(flat)
				most = most.max(flat)
		var middle := (least + most) / 2
		var half := (most - least) / 2 * (1.0 if sides > 4 else 1.15)
		if end and material == "Plate" and _body.get_bone_name(mini(column, 16)) == "Head":
			half *= 0.55  # a helmet is round on top
		for side in sides:
			var angle := TAU * (side + 0.5) / sides
			var out := u * cos(angle) + v * sin(angle)
			all[Mesh.ARRAY_VERTEX].append(
				along * (high if end else low) + u * (middle.x + cos(angle) * half.x)
				+ v * (middle.y + sin(angle) * half.y)
			)
			all[Mesh.ARRAY_NORMAL].append((out + along * (0.5 if end else -0.5)).normalized())
			all[Mesh.ARRAY_TEX_UV].append(uv)
			all[Mesh.ARRAY_TEX_UV2].append(_looks[picked[0]])
			all[Mesh.ARRAY_CUSTOM0].append_array([column, 1.0, column, 0.0])
	for side in sides:
		var next := (side + 1) % sides
		all[Mesh.ARRAY_INDEX].append_array([
			start + side, start + next, start + sides + side,
			start + next, start + sides + next, start + sides + side,
		])
	for side in range(1, sides - 1):
		all[Mesh.ARRAY_INDEX].append_array([start, start + side + 1, start + side])
		all[Mesh.ARRAY_INDEX].append_array([start + sides, start + sides + side, start + sides + side + 1])
