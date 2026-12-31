class_name FirstPerson
extends Node
## Commanding from the saddle: a look over his own army, then down to his horse
## and out into the mist. Only used when Python asks for it in `welcome`.

enum { PLANNING, DESCENDING, RIDING, WRITING, MAP, LOOSE }

const HINTS := {
	PLANNING: ["Drag: move   Right-drag: turn   Wheel: zoom", "Enter: give an order   Home: reset view   Esc: quit"],
	DESCENDING: ["", ""],
	RIDING: ["WASD: ride   Shift: gallop   Mouse: look", "Enter: write an order   M: map   Esc: free the mouse"],
	WRITING: ["Enter: send it and ride on", "Esc: ride on without sending"],
	MAP: ["M: put the map away", "Enter: write an order   PgUp/PgDn: speed"],
	LOOSE: ["Click the field: ride on   Wheel: read messages", "Esc again: quit   PgUp/PgDn: speed"],
}
const DESCENT_S := 3.5
const OVERVIEW_FOV := 42.0
const SEND_EVERY := 0.1
const OVERVIEW_MIST := Vector2(12.0, 95.0)  # metres outside his own army
const RIDING_FROM := 8.0  # metres in front of him where the mist starts
const MARGIN := 10.0  # the mist is solid this far short of `sight`
const LIFT_S := 6.0  # how long the mist takes to clear once it's over

var mode := PLANNING
var general: General
var chart := BattleMap.new()

var _game: Node3D
var _sight := 0.0
var _own := Rect2()  # his army before the battle, in battle x and y
var _descent := 0.0
var _lifted := 0.0
var _since_sent := 0.0
var _sent := Vector2.ZERO
var _started := false
var _begun := false


func build(game: Node3D, welcome: Dictionary) -> void:
	_game = game
	_sight = welcome.sight
	general = General.new(welcome, game.field)
	general.ride(Vector2.ZERO, false, 0.0, 0.0)  # stands him on the ground
	_sent = general.spot
	chart.build(welcome, game.field, general)
	game.hud.add_child(chart)
	game.hud.begin_pressed.connect(begin)
	game.hud.typed.focus_entered.connect(
		func() -> void:
			if mode == LOOSE:
				set_mode(WRITING)
	)
	game.hud.typed.text_submitted.connect(
		func(_text: String) -> void:
			if mode == WRITING:
				set_mode.call_deferred(RIDING)
	)


func set_mode(to: int) -> void:
	mode = to
	var hud: Hud = _game.hud
	Input.mouse_mode = Input.MOUSE_MODE_CAPTURED if to in [DESCENDING, RIDING] else Input.MOUSE_MODE_VISIBLE
	Engine.max_fps = 30 if to == PLANNING else 60  # looking about needs a smoother picture
	hud.show_hints(HINTS[to])
	hud.let_write(to in [PLANNING, WRITING], to == LOOSE)
	hud.begin.visible = to == PLANNING
	hud.show_notice("Click the field to ride on, or press Esc again to quit" if to == LOOSE else "")
	chart.visible = to == MAP
	hud.ending.visible = to == LOOSE
	_game.effects.show_arrows = to == PLANNING


func begin() -> void:
	if mode == PLANNING:
		set_mode(DESCENDING)


## A new second of battle.
func step(message: Dictionary, table: PackedFloat32Array) -> void:
	if not _started:
		_started = true
		_find_own(table)
		set_mode(PLANNING)
	if mode == PLANNING and not message.get("planning", false):
		begin()
	var over: bool = message.result != null
	if over and mode != LOOSE:
		set_mode(LOOSE)  # shows how it ended; a click rides on
	chart.step(table, INF if over else _sight - MARGIN)


## Puts the camera over his army, with room around it for the names of places.
func _find_own(table: PackedFloat32Array) -> void:
	_own = Rect2(general.spot, Vector2.ZERO)
	for i in range(0, table.size(), 4):
		if int(table[i + 2]) != Army.UNSEEN and _game.army.side_of(i / 4) == 0:
			_own = _own.expand(Vector2(table[i], table[i + 1]))
	var middle := _own.get_center()
	var far := maxf(230.0, maxf(_own.size.x * 1.6, _own.size.y * 1.3))
	_game.home = {"focus": Vector3(-middle.y, 0, -middle.x - 25.0), "turn": 0.0, "tilt": 0.78, "far": far}
	_game.view = _game.home.duplicate()
	_game._seen = _game.home.duplicate()
	chart.reveal_box(_own.grow(50.0))


## Runs after the overview camera has been placed, and takes over from it.
func show_at(delta: float) -> void:
	var camera: Camera3D = _game.camera
	if mode == DESCENDING:
		_descent = minf(1.0, _descent + delta / DESCENT_S)
	elif mode != PLANNING:
		_descent = 1.0
	if mode not in [PLANNING, DESCENDING]:
		_ride(delta)
	var share := smoothstep(0.0, 1.0, _descent)
	general.show_horse(delta, camera.position, share > 0.93)
	camera.h_offset = 0.0
	if _descent > 0.0:
		camera.transform = camera.transform.interpolate_with(general.pose(), share)
	_aim(camera, lerpf(OVERVIEW_FOV, General.FOV, share))
	_set_mist(delta, share)
	if mode == DESCENDING and _descent >= 1.0:
		set_mode(RIDING)
	if _descent >= 1.0 and not _begun:
		_begun = true  # only now: his far-off men vanish from the messages
		_game.link.send({"begin": true})
	chart.fit(get_viewport().get_visible_rect().size - Vector2(Hud.WIDTH, 0))


func _ride(delta: float) -> void:
	var wish := Vector2.ZERO
	if mode == RIDING:
		wish.x = _held(KEY_D) - _held(KEY_A)
		wish.y = _held(KEY_W) - _held(KEY_S)
	general.ride(wish, Input.is_physical_key_pressed(KEY_SHIFT), _game.shown.speed, delta)
	chart.reveal(general.spot, _sight - MARGIN)
	_since_sent += delta
	if _since_sent >= SEND_EVERY and general.spot != _sent:
		_since_sent = 0.0
		_sent = general.spot
		_game.link.send({"general": [snappedf(_sent.x, 0.01), snappedf(_sent.y, 0.01)]})


func _held(key: Key) -> float:
	return 1.0 if Input.is_physical_key_pressed(key) else 0.0


## The panel covers the right of the window, so the middle of the view is moved
## to the middle of what's left.
func _aim(camera: Camera3D, fov: float) -> void:
	var tall := 2.0 * camera.near * tan(deg_to_rad(fov / 2))
	var room := get_viewport().get_visible_rect().size
	camera.set_frustum(tall, Vector2(tall * Hud.WIDTH / room.y / 2, 0), camera.near, camera.far)


func _set_mist(delta: float, share: float) -> void:
	var middle := _own.get_center().lerp(general.spot, share)
	var half := (_own.size / 2).lerp(Vector2.ZERO, share)
	var reach := OVERVIEW_MIST.lerp(Vector2(RIDING_FROM, _sight - MARGIN), share)
	if _game.shown.result != null:
		_lifted = minf(1.0, _lifted + delta / LIFT_S)
		reach += Vector2(1.0, 1.6) * 900.0 * _lifted * _lifted
	Mist.set_wall(Rect2(middle - half, half * 2), reach)


# -- keys and mouse ------------------------------------------------------------


## True if the key was used up here.
func take_key(event: InputEventKey) -> bool:
	if event.echo and event.keycode in [KEY_ENTER, KEY_KP_ENTER, KEY_ESCAPE, KEY_M]:
		return mode != WRITING or event.keycode != KEY_M
	if mode == DESCENDING:
		return true
	match event.keycode:
		KEY_ESCAPE:
			if mode in [PLANNING, LOOSE]:
				return false
			set_mode(LOOSE if mode == RIDING else RIDING)
			return true
		KEY_ENTER, KEY_KP_ENTER:
			if mode in [RIDING, MAP, LOOSE] and _game.shown.result == null:
				set_mode(WRITING)
				return true
			return false
		KEY_M:
			if mode in [RIDING, MAP]:
				set_mode(RIDING if mode == MAP else MAP)
				return true
		KEY_HOME:
			return mode != PLANNING
	return false


## True if the mouse was used up here.
func take_mouse(event: InputEvent) -> bool:
	if mode == PLANNING:
		return false
	if mode == RIDING and event is InputEventMouseMotion:
		general.look(event.relative)
	elif mode in [LOOSE, WRITING] and event is InputEventMouseButton and event.pressed and event.button_index == 1:
		set_mode(RIDING)
	return true


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT and mode == RIDING:
		set_mode(LOOSE)


# -- names over the field ------------------------------------------------------


## True if a name should float over this officer's men.
func names(post: Dictionary) -> bool:
	if mode == PLANNING:
		return true
	return mode in [RIDING, LOOSE] and post.get("seen", true) and general.spot.distance_to(Vector2(post.x, post.y)) < _sight * 0.6
