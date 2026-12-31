class_name General
extends RefCounted
## The player on his horse. The window decides where he is; Python is only told.

const EYE := 0.86  # metres above the horse's back
const BOB := 0.45  # how much of its bounce he feels: all of it is sickening
const BACK := 1.47  # how high its back is, standing
const FOV := 65.0
const LOOK := 0.0025  # radians per pixel of mouse
const TILT_RANGE := Vector2(-1.2, 0.9)
const SWIM := -1.7  # as deep as the horse sinks in the river

var spot := Vector2.ZERO  # battle x and y
var turn := 0.0  # 0 looks at the enemy, more is left
var tilt := -0.06
var heading := 0.0  # the way the horse faces
var horse := Horse.new(3, Color(0.30, 0.035, 0.04))

var _bounds: Array
var _speeds: Array
var _field: Field
var _motion := Vector2.ZERO
var _high := INF  # eases over bumps


func _init(welcome: Dictionary, field: Field) -> void:
	spot = Vector2(welcome.general[0], welcome.general[1])
	_bounds = welcome.bounds
	_speeds = welcome.ride_speeds
	_field = field
	const Part := SoldierModel.Part
	horse.carry(Army.wears([Part.HELMET, Part.CREST_WIDE, Part.CLOAK]))
	field.add_child(horse)


func look(moved: Vector2) -> void:
	turn = wrapf(turn - moved.x * LOOK, -PI, PI)
	tilt = clampf(tilt - moved.y * LOOK, TILT_RANGE.x, TILT_RANGE.y)


## `wish`: x to the right, y ahead, each -1 to 1. `pace`: how fast the battle runs.
func ride(wish: Vector2, gallop: bool, pace: float, delta: float) -> void:
	var speed: float = _speeds[1 if gallop else 0]
	var ahead := Vector2(cos(turn), sin(turn))
	var right := Vector2(sin(turn), -cos(turn))
	if wish.y < 0.0:
		speed = _speeds[0] * 0.5  # horses don't like going backwards
	var goal := (ahead * wish.y + right * wish.x).limit_length() * speed
	_motion = _motion.lerp(goal, 1.0 - exp(-delta * 3.5))
	if goal == Vector2.ZERO and _motion.length() < 0.2:
		_motion = Vector2.ZERO
	spot += _motion * pace * delta
	for solid in _field.solids:
		var gap := spot - Vector2(solid.x, solid.y)
		var room := solid.z + 0.8
		if gap.length_squared() < room * room:
			spot = Vector2(solid.x, solid.y) + (gap.normalized() if gap else Vector2.RIGHT) * room
	spot.x = clampf(spot.x, _bounds[0], _bounds[1])
	spot.y = clampf(spot.y, _bounds[2], _bounds[3])
	if _motion.length() > 0.4 and wish.y >= 0.0:
		heading = lerp_angle(heading, _motion.angle(), 1.0 - exp(-delta * 5.0))
	elif absf(angle_difference(heading, turn)) > 1.1:  # he looks over his shoulder: it steps round
		heading = lerp_angle(heading, turn, 1.0 - exp(-delta * 2.0))
	var ground := maxf(_field.height(spot.x, spot.y), SWIM)
	_high = ground if _high == INF else lerpf(_high, ground, 1.0 - exp(-delta * 10.0))


func is_moving() -> bool:
	return _motion != Vector2.ZERO


## Where his eyes are and what they look at.
func pose() -> Transform3D:
	var bounce := (horse.seat().y - BACK) * BOB
	var looking := Basis.from_euler(Vector3(tilt, turn, 0))
	return Transform3D(looking, Vector3(-spot.y, _high + BACK + EYE + bounce, -spot.x))


func show_horse(delta: float, eye: Vector3, mounted: bool) -> void:
	horse.stand(_field, spot, heading)
	horse.position.y = _high
	horse.rider.visible = not mounted  # or he'd see the inside of his own head
	horse.show_at(_motion.length(), delta, eye)
