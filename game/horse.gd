class_name Horse
extends Node3D
## A horse and whoever is on it. Move the node about, then call show_at with how
## fast it's going; it picks its own pace.

const MODEL := preload("res://art/soldiers/horse.res")
const FPS := 30.0
const CHANGE_S := 0.25  # to blend from one pace to another
const NEAR := 30.0  # metres; beyond this a simpler one is drawn
## Coat, then mane, tail and legs, dapples, white socks.
const COATS := [
	[Color(0.40, 0.20, 0.10), Color(0.10, 0.09, 0.08), 0.0, true],  # bay
	[Color(0.47, 0.25, 0.13), Color(0.42, 0.24, 0.14), 0.0, true],  # chestnut
	[Color(0.155, 0.14, 0.13), Color(0.09, 0.085, 0.08), 0.0, false],  # black
	[Color(0.56, 0.55, 0.53), Color(0.28, 0.27, 0.27), 1.0, false],  # dapple grey
	[Color(0.56, 0.45, 0.29), Color(0.14, 0.11, 0.09), 0.0, false],  # dun
	[Color(0.28, 0.17, 0.11), Color(0.12, 0.09, 0.08), 0.0, false],  # dark bay
]
## Pace -> the speed it takes over at, and metres it covers in one stride.
const PACES := {"idle": [0.0, 0.0], "walk": [0.3, 1.7], "trot": [2.4, 2.6], "gallop": [5.5, 5.0]}
const SITS := 0.93  # how high a rider's hips are in his own model

var rider: MeshInstance3D

var _body := MeshInstance3D.new()
var _paint := ShaderMaterial.new()
var _clip := "idle"
var _frame := 0.0
var _last := Vector3(0, 1, 0)
var _changed := 1.0


## `coat`: which of COATS. `cloth`: the colour under the saddle.
func _init(coat: int, cloth: Color) -> void:
	_paint.shader = preload("res://shaders/horse.gdshader")
	_paint.set_shader_parameter("poses", ImageTexture.create_from_image(MODEL.poses))
	_paint.set_shader_parameter("skin", _skin())
	var look: Array = COATS[coat % COATS.size()]
	for i in 4:
		_paint.set_shader_parameter(["coat", "points", "dapple", "socks"][i], look[i])
	_paint.set_shader_parameter("cloth", cloth)
	_body.mesh = MODEL.meshes[0]
	_body.material_override = _paint
	_body.custom_aabb = AABB(Vector3(-1.5, 0, -2), Vector3(3, 3.5, 4))
	add_child(_body)
	_frame = randf() * MODEL.clips.idle[1]
	var patch := MeshInstance3D.new()
	var flat := PlaneMesh.new()
	flat.size = Vector2(1.3, 2.7)
	patch.mesh = flat
	patch.material_override = ShaderMaterial.new()
	patch.material_override.shader = preload("res://shaders/blob.gdshader")
	patch.position = Vector3(0, 0.06, -0.1)
	patch.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(patch)


## The same coats for cavalry, whose horses are part of their own model.
static func paint_for_many(model: SoldierModel, cloth: Color) -> ShaderMaterial:
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/mount.gdshader")
	paint.set_shader_parameter("poses", ImageTexture.create_from_image(model.poses))
	paint.set_shader_parameter("skin", _skin())
	paint.set_shader_parameter("cloth", cloth)
	for i in 4:
		var all := COATS.map(func(coat: Array) -> Variant: return coat[i])
		var name: String = ["coats", "points", "dapples", "socks"][i]
		paint.set_shader_parameter(name, PackedColorArray(all) if i < 2 else PackedFloat32Array(all.map(func(one: Variant) -> float: return float(one))))
	return paint


static var _shared_skin: ImageTexture


static func _skin() -> ImageTexture:
	if _shared_skin == null:
		var picture: Image = MODEL.skin.duplicate()
		picture.generate_mipmaps()
		_shared_skin = ImageTexture.create_from_image(picture)
	return _shared_skin


## `parts`: what he wears, as Army.wears gives it.
func carry(parts: int, look := "red") -> void:
	var paint := Army.paint_for(Army.LEGIONARY, look)
	var row: Array = Army.LEGIONARY.clips.ride
	paint.set_shader_parameter("lone_clip", Vector3(row[0], row[1], 0))
	paint.set_shader_parameter("lone_kind", float(parts))
	rider = MeshInstance3D.new()
	rider.mesh = Army.LEGIONARY.meshes[0]
	rider.material_override = paint
	rider.custom_aabb = AABB(Vector3(-1, 0, -1), Vector3(2, 2.4, 2))
	add_child(rider)


## Stands him at battle x and y, facing `heading` (0 is towards the enemy, more
## is left), tipped to suit the slope.
func stand(field: Field, spot: Vector2, heading: float) -> void:
	var ahead := Vector2(cos(heading), sin(heading)) * 0.9
	var front := field.height(spot.x + ahead.x, spot.y + ahead.y)
	var behind := field.height(spot.x - ahead.x, spot.y - ahead.y)
	position = Vector3(-spot.y, maxf((front + behind) / 2.0, General.SWIM), -spot.x)
	rotation = Vector3(-atan((front - behind) / 1.8), heading + PI, 0)


## `speed` in metres a second as it's seen, so faster battles gallop faster.
func show_at(speed: float, delta: float, eye: Vector3) -> void:
	var pace := "idle"
	for name: String in PACES:
		# A little reluctant to change down, or it would flicker between two.
		if speed > PACES[name][0] * (0.85 if name == _clip else 1.0) and PACES[name][0] >= PACES[pace][0]:
			pace = name
	if pace != _clip:
		_last = _now()
		_changed = 0.0
		_clip = pace
		_frame = 0.0
	var count: float = MODEL.clips[_clip][1]
	var strides: float = speed / PACES[_clip][1] if PACES[_clip][1] else FPS / count
	_frame = fmod(_frame + minf(strides, 2.6 * FPS / count) * count * delta, count)
	_changed = minf(1.0, _changed + delta / CHANGE_S)
	_paint.set_shader_parameter("clip", _now())
	_paint.set_shader_parameter("last_clip", _last)
	_paint.set_shader_parameter("changed", _changed)
	_body.mesh = MODEL.meshes[0 if global_position.distance_to(eye) < NEAR else 1]
	if rider:
		rider.position = seat() + Vector3(0, -SITS + 0.09, -0.03)
		rider.mesh = Army.LEGIONARY.meshes[0 if global_position.distance_to(eye) < NEAR else 1]


func _now() -> Vector3:
	return Vector3(MODEL.clips[_clip][0], MODEL.clips[_clip][1], _frame)


## Where his back is now, in this node's space.
func seat() -> Vector3:
	return _seat_in(_last).lerp(_seat_in(_now()), _changed)


func _seat_in(which: Vector3) -> Vector3:
	var first := int(which.z)
	var next := (first + 1) % int(which.y)
	return MODEL.seat[int(which.x) + first].lerp(MODEL.seat[int(which.x) + next], which.z - first)
