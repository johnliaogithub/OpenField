extends "res://tools/baker.gd"
## Builds art/soldiers/horse.res:
##   godot --headless --path game --script res://tools/bake_horse.gd -- <art folder>
##
## "Bay Horse" by vinish.dev, with a saddle, bridle and reins added. The coat is
## coloured by shaders/horse.gdshader.

const OUT := "res://art/soldiers/horse.res"
const BODY := "horse/bay-horse.glb"
const DETAIL := [9000, 2500]
const CELL := 1024
const CLIPS := {
	"idle": ["Idle"], "look": ["Look Around"], "walk": ["Walk"], "trot": ["Trot"],
	"gallop": ["Gallop"], "rear": ["Rear Up"], "fall": ["Death"],
}
const SEAT := Vector3(0, 0, -0.02)  # along his back; the height is measured

var _back := {}  # z, to the nearest 4 cm -> height of his back


func _initialize() -> void:
	await process_frame  # animations only play once the tree is running
	var body := _open_body(BODY)
	var model := SoldierModel.new()
	model.skin = Image.create_empty(CELL * 2, CELL, false, Image.FORMAT_RGB8)
	var pieces := []
	for part: MeshInstance3D in body.find_children("*", "MeshInstance3D", true, false):
		var from := _indices.size()
		_add_part(part, model.skin)
		pieces.append([from, _indices.size(), {"Body": 1.0, "Head": 0.32}.get(String(part.name), 0.012)])
	_measure_back()
	_bake_own_poses(model, CLIPS)
	var tack := _indices.size()
	_add_saddle()
	_add_reins()
	for most: int in DETAIL:
		var kept := pieces.duplicate()
		kept.append([tack, _indices.size(), 1e6])  # all of it
		model.meshes.append(_thinned_but(kept, most, tack))
	_save(model, OUT)
	quit()


## Thins the animal; the tack is already as simple as it can be.
func _thinned_but(pieces: Array, most: int, tack: int) -> ArrayMesh:
	var animal: Array = pieces.filter(func(piece: Array) -> bool: return piece[0] < tack)
	var total := 0.0
	for piece: Array in animal:
		total += piece[2]
	pieces[-1][2] = total * (_indices.size() - tack) / 3.0 / most
	return _thinned(pieces, most + (_indices.size() - tack) / 3 + 3)


## Remembers where the rider sits in every frame.
func _posed(model: SoldierModel, pose: Array, _clip: String, _share: float) -> void:
	model.seat.append(pose[_body.find_bone("Spine2")] * Vector3(SEAT.x, _height(SEAT.z), SEAT.z))


func _add_part(part: MeshInstance3D, skin: Image) -> void:
	var arrays := part.mesh.surface_get_arrays(0)
	var paint: BaseMaterial3D = part.mesh.surface_get_material(0)
	var eye := paint.resource_name == "Eye"
	var half := 1 if paint.resource_name == "Head" else 0
	if not eye:
		var picture := paint.albedo_texture.get_image()
		if picture.is_compressed():
			picture.decompress()
		picture.convert(Image.FORMAT_RGB8)
		picture.resize(CELL, CELL, Image.INTERPOLATE_LANCZOS)
		skin.blit_rect(picture, Rect2i(0, 0, CELL, CELL), Vector2i(half * CELL, 0))
	var start := _points.size()
	for i in arrays[Mesh.ARRAY_VERTEX].size():
		var rested := _rested(part, arrays, i)
		_points.append(rested[0])
		_normals.append(rested[1])
		var uv: Vector2 = arrays[Mesh.ARRAY_TEX_UV][i].clampf(0.002, 0.998)
		_uvs.append(Vector2((uv.x + half) / 2.0, uv.y))
		_looks.append(Vector2(0, 1.0 if eye else 0.0))
		# HAIR is his coat; ARMOUR stands for his head, where the bridle goes.
		_tags.append(_tag(Part.BODY, Stuff.PLAIN if eye else Stuff.ARMOUR if half else Stuff.HAIR))
		_grips.append_array([rested[2].x, rested[2].y, rested[2].z, rested[2].w])
	for index: int in arrays[Mesh.ARRAY_INDEX]:
		_indices.append(index + start)


func _measure_back() -> void:
	for point in _points:
		if absf(point.x) < 0.03 and point.z > -0.6 and point.z < 0.45:
			var slot := roundi(point.z / 0.04)
			_back[slot] = maxf(_back.get(slot, 0.0), point.y)
	print("back: ", _height(-0.02))


func _height(z: float) -> float:
	var low := floori(z / 0.04)
	return lerpf(_back.get(low, 1.35), _back.get(low + 1, 1.35), z / 0.04 - low)


## A Roman saddle: a leather seat with a raised horn at each corner.
func _add_saddle() -> void:
	const WIDE := 9
	const LONG := 11
	var points := PackedVector3Array()
	for row in LONG:
		var z := lerpf(-0.27, 0.22, float(row) / (LONG - 1))
		for i in WIDE:
			var across := (float(i) / (WIDE - 1) - 0.5) * 2.0
			var end := absf(float(row) / (LONG - 1) - 0.5) * 2.0
			var horn := pow(end, 6.0) * (0.045 + 0.085 * exp(-pow((absf(across) - 0.6) / 0.22, 2.0)))
			points.append(Vector3(across * 0.21, _height(z) + 0.028 + horn - 0.15 * across * across, z))
	var bone := _body.find_bone("Spine2")
	_add_shape(points, _sheet(points.size(), WIDE), Vector2.ZERO, Vector2(1, 0.15), _tag(Part.BODY, Stuff.CLOTH),
		func(_point: Vector3) -> Vector4: return Vector4(bone, 1, bone, 0))


## Two straps from his mouth to just in front of the saddle.
func _add_reins() -> void:
	var head := _body.find_bone("Head_2")
	var hold := _body.find_bone("Spine2")
	const STEPS := 14
	for side: float in [-1.0, 1.0]:
		var from := Vector3(0.062 * side, 1.555, 1.165)
		var to := Vector3(0.055 * side, _height(0.2) + 0.30, 0.30)
		var points := PackedVector3Array()
		for i in STEPS + 1:
			var share := float(i) / STEPS
			var spot := from.lerp(to, share)
			spot.x += side * 0.10 * sin(share * PI)  # round his neck
			spot.y -= 0.10 * sin(share * PI)
			points.append(spot + Vector3.UP * 0.011)
			points.append(spot - Vector3.UP * 0.011)
		_add_shape(points, _sheet(points.size(), 2), Vector2.ZERO, Vector2(1, 0.1), _tag(Part.BODY, Stuff.CLOTH),
			func(point: Vector3) -> Vector4:
				var share := clampf((point.z - to.z) / (from.z - to.z), 0.0, 1.0)
				return Vector4(head, share, hold, 1.0 - share) if share >= 0.5 else Vector4(hold, 1.0 - share, head, share))
