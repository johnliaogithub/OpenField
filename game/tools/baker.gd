extends SceneTree
## What the bakers share: reading a model, writing its poses, thinning its mesh.
## See bake_soldier.gd, bake_viking.gd and bake_horse.gd.

const FPS := 30.0
const Part := SoldierModel.Part
const Stuff := SoldierModel.Stuff

var _body: Skeleton3D
var _body_player: AnimationPlayer
var _rest: Array[Vector3] = []
var _names := {}  # the legionary's name for a bone -> this body's, if it differs
var _keeps_twist := false  # bent limbs keep the roll their animation gave them

var _points := PackedVector3Array()
var _normals := PackedVector3Array()
var _uvs := PackedVector2Array()
var _looks := PackedVector2Array()  # dye share, shine
var _tags := PackedColorArray()  # part, stuff, and two spare numbers
var _grips := PackedFloat32Array()  # bone, weight, bone, weight
var _indices := PackedInt32Array()


func _art() -> String:
	return OS.get_cmdline_user_args()[0]


func _open_body(path: String) -> Node:
	var body := _open(_art().path_join(path))
	_body = body.find_children("*", "Skeleton3D", true, false)[0]
	_body_player = body.find_children("*", "AnimationPlayer", true, false)[0]
	for i in _body.get_bone_count():
		_rest.append(_body.get_bone_global_rest(i).origin)
	return body


func _open(path: String) -> Node:
	var file := GLTFDocument.new()
	var state := GLTFState.new()
	if file.append_from_file(path, state) != OK:
		push_error("Can't read " + path)
	var scene := file.generate_scene(state)
	root.add_child(scene)
	return scene


func _save(model: SoldierModel, path: String) -> void:
	for mesh in model.meshes:
		print(mesh.surface_get_array_index_len(0) / 3, " triangles")
	print("Saved: ", error_string(ResourceSaver.save(model, path, ResourceSaver.FLAG_COMPRESS)))


## Each entry moves a point from the resting body to the posed one.
func _own_pose() -> Array:
	var pose := []
	for i in _rest.size():
		pose.append(_body.get_bone_global_pose(i) * _body.get_bone_global_rest(i).affine_inverse())
	return pose


static func _write_pose(all: PackedFloat32Array, pose: Array) -> void:
	for t: Transform3D in pose:
		var b := t.basis
		all.append_array([
			b.x.x, b.y.x, b.z.x, t.origin.x, b.x.y, b.y.y, b.z.y, t.origin.y,
			b.x.z, b.y.z, b.z.z, t.origin.z,
		])


## Bakes the body's own animations. name -> [source, seconds to skip].
func _bake_own_poses(model: SoldierModel, clips: Dictionary) -> void:
	var all := PackedFloat32Array()
	var rows := 0
	var wide := 0
	for clip: String in clips:
		var source: String = clips[clip][0]
		var length := _body_player.get_animation(source).length
		var from: float = clips[clip][1] if clips[clip].size() > 1 else 0.0
		var count := maxi(2, int((length - from) * FPS))
		_body.reset_bone_poses()  # or bones this clip leaves alone keep the last one's
		_body_player.play(source)
		for frame in count:
			_body_player.seek(minf(from + frame / FPS, length - 0.001), true)
			var pose := _own_pose()
			_posed(model, pose, clip, float(frame) / count)
			_write_pose(all, pose)
			wide = pose.size()
		model.clips[clip] = [rows, count]
		rows += count
	model.poses = Image.create_from_data(wide * 3, rows, false, Image.FORMAT_RGBAF, all.to_byte_array())
	print(rows, " frames")


## A chance to change a pose, or add columns to it, before it's written.
func _posed(_model: SoldierModel, _pose: Array, _clip: String, _share: float) -> void:
	pass


# -- bending bodies --------------------------------------------------------------


func _bone(name: String) -> int:
	return _body.find_bone(_names.get(name, name))


## Everything that hangs from a bone: fingers from a hand, toes from a foot.
func _below(bone: int) -> Array[int]:
	var all: Array[int] = []
	for child in _body.get_bone_children(bone):
		all.append(child)
		all.append_array(_below(child))
	return all


## Moves a bone and all that hangs from it.
func _put(pose: Array, bone: int, to: Transform3D) -> void:
	var move: Transform3D = to * pose[bone].affine_inverse()
	for other in _below(bone):
		pose[other] = move * pose[other]
	pose[bone] = to


## Turns the body above the hips by `turn` and moves it by `shift`. His feet stay
## where they are. `level`: how much of the turn his head undoes, 0 to 1.
func _lean(pose: Array, turn: Basis, shift: Vector3, level := 1.0) -> void:
	var hips := _bone("Hips")
	var legs := []
	var still: Array[int] = []
	for side: String in ["L", "R"]:
		var joints := [_bone("UpperLeg_" + side), _bone("LowerLeg_" + side), _bone("Foot_" + side)]
		var knee: Vector3 = pose[joints[1]] * _rest[joints[1]] - pose[joints[0]] * _rest[joints[0]]
		legs.append([joints, pose[joints[2]], knee + Vector3.BACK * 0.1])
		still.append(joints[0])
		still.append_array(_below(joints[0]))
	var waist := _bone("Spine")
	var pivot: Vector3 = pose[waist] * _rest[waist]
	var twist := Transform3D(turn, pivot + shift) * Transform3D(Basis.IDENTITY, -pivot)
	var neck := _bone("Neck")
	var looks: Basis = pose[neck].basis
	for bone in _rest.size():
		if bone == hips:
			pose[bone] = Transform3D(Basis.IDENTITY, shift) * pose[bone]
		elif bone not in still:
			pose[bone] = twist * pose[bone]
	var faces := Basis(Quaternion(pose[neck].basis.orthonormalized()).slerp(Quaternion(looks.orthonormalized()), level))
	_put(pose, neck, Transform3D(faces, pose[neck] * _rest[neck]) * Transform3D(Basis.IDENTITY, -_rest[neck]))
	for leg: Array in legs:
		var joints: Array = leg[0]
		_bend(pose, joints, pose[hips] * _rest[joints[0]], leg[1] * _rest[joints[2]], leg[2])
		_put(pose, joints[2], leg[1])


static func _moment(moments: Array, time: float) -> Array:
	for i in range(1, moments.size()):
		if time <= moments[i][0] or i == moments.size() - 1:
			var share := smoothstep(moments[i - 1][0], moments[i][0], time)
			var mixed := []
			for k in range(1, moments[i].size()):
				mixed.append(lerp(moments[i - 1][k], moments[i][k], share))
			return mixed
	return []


## Bends an arm so its wrist is at `target`, or as near as it goes. The elbow
## points towards `out`. Returns where the wrist ended up.
func _reach(pose: Array, side: String, target: Vector3, out: Vector3) -> Vector3:
	var upper := _bone("UpperArm_" + side)
	var joints := [upper, _bone("LowerArm_" + side), _bone("Hand_" + side)]
	return _bend(pose, joints, pose[upper] * _rest[upper], target, out)


## The same for any three joints in a row: arm or leg, from `shoulder` down.
func _bend(pose: Array, joints: Array, shoulder: Vector3, target: Vector3, out: Vector3) -> Vector3:
	var upper: int = joints[0]
	var lower: int = joints[1]
	var hand: int = joints[2]
	var a := _rest[upper].distance_to(_rest[lower])
	var b := _rest[lower].distance_to(_rest[hand])
	var way := target - shoulder
	var far := clampf(way.length(), absf(a - b) + 0.02, (a + b) * 0.985)
	way = way.normalized()
	var along := (a * a - b * b + far * far) / (2.0 * far)
	var aside := (out - way * out.dot(way)).normalized()
	var elbow := shoulder + way * along + aside * sqrt(maxf(0.0, a * a - along * along))
	var wrist := shoulder + way * far
	var held: Basis = pose[lower].basis.inverse() * pose[hand].basis if _keeps_twist else Basis.IDENTITY
	_aim(pose, upper, lower, shoulder, elbow - shoulder)
	_aim(pose, lower, hand, elbow, wrist - elbow)
	_put(pose, hand, Transform3D(pose[lower].basis * held, wrist) * Transform3D(Basis.IDENTITY, -_rest[hand]))
	return wrist


## Points a bone at the next one along: its root at `at`, going `way`.
func _aim(pose: Array, bone: int, next: int, at: Vector3, way: Vector3) -> void:
	var rests := (_rest[next] - _rest[bone]).normalized()
	var turn := Basis(Quaternion(rests, way.normalized()))
	if _keeps_twist:
		var was: Basis = pose[bone].basis.orthonormalized()
		turn = Basis(Quaternion((was * rests).normalized(), way.normalized())) * was
	pose[bone] = Transform3D(turn, at) * Transform3D(Basis.IDENTITY, -_rest[bone])


func _along(y: Vector3, hint: Vector3) -> Basis:
	var x := y.cross(hint).normalized()
	return Basis(x, y, x.cross(y))


static func _tag(part: int, stuff: int, across := Vector2.ZERO) -> Color:
	return Color(part / 16.0, stuff / 16.0, across.x, across.y)


## Where a point of a skinned mesh rests, its normal, and its two main bones.
func _rested(part: MeshInstance3D, arrays: Array, i: int) -> Array:
	var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
	var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
	var each := bones.size() / arrays[Mesh.ARRAY_VERTEX].size() as int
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
		point += weight * (placed * arrays[Mesh.ARRAY_VERTEX][i])
		normal += weight * (placed.basis.inverse().transposed() * arrays[Mesh.ARRAY_NORMAL][i])
		if weight > best.y:
			best = Vector4(bone, weight, best.x, best.y)
		elif weight > best.w:
			best = Vector4(best.x, best.y, bone, weight)
	var total := best.y + best.w
	return [point, normal.normalized(), Vector4(best.x, best.y / total, best.z, best.w / total)]


## Points of our own making, all on one bone or blended between two.
func _add_shape(points: PackedVector3Array, faces: PackedInt32Array, uv: Vector2, look: Vector2, tag: Color, grip: Callable) -> void:
	var start := _points.size()
	var normals := PackedVector3Array()
	normals.resize(points.size())
	for i in range(0, faces.size(), 3):
		var a := points[faces[i]]
		var normal := (points[faces[i + 2]] - a).cross(points[faces[i + 1]] - a)
		for k in 3:
			normals[faces[i + k]] += normal
	for i in points.size():
		_points.append(points[i])
		_normals.append(normals[i].normalized())
		_uvs.append(uv)
		_looks.append(look)
		_tags.append(tag)
		var held: Vector4 = grip.call(points[i])
		_grips.append_array([held.x, held.y, held.z, held.w])
	for i in faces:
		_indices.append(i + start)


## A sheet `across` points wide, drawn from both sides.
static func _sheet(count: int, across: int) -> PackedInt32Array:
	var faces := PackedInt32Array()
	for i in count - across:
		if (i + 1) % across:
			faces.append_array([i, i + 1, i + across, i + 1, i + across + 1, i + across])
	return faces


func _mesh(arrays: Array) -> ArrayMesh:
	var mesh := ArrayMesh.new()
	var layout := Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT
	layout |= Mesh.ARRAY_CUSTOM_RGBA8_UNORM << Mesh.ARRAY_FORMAT_CUSTOM1_SHIFT
	# Not as vertex colours: drawing many at once mixes each man's own numbers in.
	var tags := PackedByteArray()
	for tag: Color in arrays[Mesh.ARRAY_COLOR]:
		tags.append_array([tag.r8, tag.g8, tag.b8, tag.a8])
	arrays[Mesh.ARRAY_COLOR] = null
	arrays[Mesh.ARRAY_CUSTOM1] = tags
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, layout)
	return mesh


## Keeps each piece's share of `most` triangles. `pieces`: [first index, one
## past the last, share]. Unlike merging, this never smears a painted texture.
func _thinned(pieces: Array, most: int) -> ArrayMesh:
	return _mesh(_thinned_arrays(pieces, most))


func _thinned_arrays(pieces: Array, most: int) -> Array:
	var total := 0.0
	for piece: Array in pieces:
		total += piece[2]
	var kept := PackedInt32Array()
	for piece: Array in pieces:
		var faces := _indices.slice(piece[0], piece[1])
		var goal := maxi(12, int(most * piece[2] / total) * 3)
		if goal < faces.size():
			var fewer := _simpler(faces, goal)
			print("  ", faces.size() / 3, " -> ", fewer.size() / 3, " of ", goal / 3)
			kept.append_array(fewer)
		else:
			kept.append_array(faces)
	var where := {}
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	var points := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()
	var looks := PackedVector2Array()
	var tags := PackedColorArray()
	var grips := PackedFloat32Array()
	var faces := PackedInt32Array()
	for i in kept:
		if not where.has(i):
			where[i] = points.size()
			points.append(_points[i])
			normals.append(_normals[i])
			uvs.append(_uvs[i])
			looks.append(_looks[i])
			tags.append(_tags[i])
			grips.append_array(_grips.slice(i * 4, i * 4 + 4))
		faces.append(where[i])
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_TEX_UV2] = looks
	arrays[Mesh.ARRAY_COLOR] = tags
	arrays[Mesh.ARRAY_CUSTOM0] = grips
	arrays[Mesh.ARRAY_INDEX] = faces
	return arrays


func _simpler(faces: PackedInt32Array, goal: int) -> PackedInt32Array:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	var where := {}
	var back := PackedInt32Array()
	var points := PackedVector3Array()
	var local := PackedInt32Array()
	for i in faces:
		if not where.has(i):
			where[i] = back.size()
			back.append(i)
			points.append(_points[i])
		local.append(where[i])
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_INDEX] = local
	var tool := SurfaceTool.new()
	tool.create_from_arrays(arrays)
	var result := PackedInt32Array()
	for i in tool.generate_lod(1.0, goal):
		result.append(back[i])
	return result if result.size() <= goal * 1.3 else _best_clumped(faces, goal)


## Keeps to the painted picture's seams as well as `goal` allows.
func _best_clumped(faces: PackedInt32Array, goal: int) -> PackedInt32Array:
	for grain: float in [12.0, 5.0, 2.0]:
		var result := _clumped(faces, goal, grain)
		if result.size() > goal / 2:
			return result
	return _clumped(faces, goal, 0.0)


## For meshes made of loose scraps (hair, fur), which can't be thinned edge by
## edge: points sharing a small cube become one. Halves its way to a cube size.
func _clumped(faces: PackedInt32Array, goal: int, grain: float) -> PackedInt32Array:
	var small := 0.002
	var large := 0.25
	var best := PackedInt32Array()
	for attempt in 11:
		var size := (small + large) / 2
		var chosen := {}  # a cube -> the point that stands for it
		var result := PackedInt32Array()
		var seen := {}
		for i in range(0, faces.size(), 3):
			var corners: Array[int] = []
			for k in 3:
				var point := faces[i + k]
				# Not across the seams of the painted picture, or from leg to leg.
				var key := [Vector3i((_points[point] / size).round()), Vector2i((_uvs[point] * grain).round()), _tags[point].g, _grips[point * 4]]
				if not chosen.has(key):
					chosen[key] = point
				corners.append(chosen[key])
			if corners[0] == corners[1] or corners[1] == corners[2] or corners[0] == corners[2]:
				continue
			var sorted := corners.duplicate()
			sorted.sort()
			if not seen.has(sorted):
				seen[sorted] = true
				result.append_array(corners)
		if result.size() > goal:
			small = size
		else:
			large = size
			best = result
	return best


## For far away: one tapered tube round some points, all on one bone.
func _add_tube(all: Array, picked: PackedInt32Array, column: int, along: Vector3, sides: int, top := 1.0) -> void:
	var low := INF
	var high := -INF
	for i in picked:
		low = minf(low, _points[i].dot(along))
		high = maxf(high, _points[i].dot(along))
	var u := along.cross(Vector3.BACK if absf(along.z) < 0.9 else Vector3.UP).normalized()
	var v := u.cross(along)
	var uv := _uvs[picked[picked.size() / 2]]  # one spot of its colour will do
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
		if end:
			half *= top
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
			all[Mesh.ARRAY_COLOR].append(_tags[picked[0]])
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
