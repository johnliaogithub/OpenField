extends Node3D
## The 3D window. Draws the battle that Python runs and sends back orders.
## Start it with: python scripts/play.py --view 3d

const QUALITIES := ["low", "medium", "high"]
const SPEEDS := [1.0, 2.0, 4.0, 8.0]
const HOME := {"focus": Vector3(0, 0, -78), "turn": 0.0, "tilt": 0.66, "far": 255.0}
## In the order they stand, left to right: three officers, or six centurions.
const OFFICER_COLORS := [
	Color("26766a"), Color("b26c1c"), Color("7e387a"), Color("6f7d22"), Color("b5547a"), Color("4f6070"),
]
const MOST_WAITING := 3
const TILT_RANGE := Vector2(0.12, 1.45)
const FAR_RANGE := Vector2(5.0, 420.0)

var link := Link.new()
var field := Field.new()
var army := Army.new()
var effects := Effects.new()
var hud := Hud.new()
var camera := Camera3D.new()
var view := HOME.duplicate()  # where the camera is heading; it glides there
var steps: Array[Dictionary] = []  # received, not shown yet
var shown := {}  # the step being drawn
var share := 1.0
var home := HOME.duplicate()
var ride: FirstPerson  # only if the player commands from his horse

var quality := 0  # an index into QUALITIES

var _seen := HOME.duplicate()
var _places := []
var _commander := {}  # his name and wing, if someone stands between you and the officers
var _officers := []
var _step_seconds := 1.0
var _over := false
var _world := Environment.new()
var _sun := DirectionalLight3D.new()


func _ready() -> void:
	camera.fov = 42
	camera.near = 0.2
	camera.far = 1600
	add_child(camera)
	var port := 0
	for argument in OS.get_cmdline_user_args():
		if argument.begins_with("--port="):
			port = int(argument.trim_prefix("--port="))
		elif argument.begins_with("--quality="):
			quality = maxi(0, QUALITIES.find(argument.trim_prefix("--quality=")))
	_light()
	get_viewport().msaa_3d = [Viewport.MSAA_DISABLED, Viewport.MSAA_2X, Viewport.MSAA_4X][quality]
	if port == 0:
		printerr("Start the game with: python scripts/play.py --view 3d")
		get_tree().quit(1)
		return
	link.open(port)


func _light() -> void:
	var sun := _sun
	sun.rotation = Vector3(-0.72, 0.75, 0)
	sun.light_color = Color(1.0, 0.90, 0.76)
	sun.light_energy = 1.5
	sun.shadow_enabled = quality > 0
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun.directional_shadow_max_distance = 330
	add_child(sun)
	var paint := ProceduralSkyMaterial.new()
	paint.sky_top_color = Color(0.34, 0.38, 0.43)
	paint.sky_horizon_color = Color(0.60, 0.59, 0.55)
	paint.ground_horizon_color = Color(0.60, 0.59, 0.55)
	var world := _world
	world.background_mode = Environment.BG_SKY
	world.sky = Sky.new()
	world.sky.sky_material = paint
	world.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.ambient_light_color = Color(0.62, 0.66, 0.72)
	world.ambient_light_energy = 0.75
	world.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	world.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	var holder := WorldEnvironment.new()
	holder.environment = world
	add_child(holder)


func _build(welcome: Dictionary) -> void:
	_places = welcome.places
	_officers = welcome.officers
	_step_seconds = welcome.seconds_per_step
	var by_wing := {}
	var by_any := {}
	for i in _officers.size():
		by_wing[_officers[i].wing] = OFFICER_COLORS[i]
		by_any[_officers[i].wing] = OFFICER_COLORS[i]
		by_any[_officers[i].name] = OFFICER_COLORS[i]
	if welcome.get("commander"):
		_commander = welcome.commander
		by_wing[_commander.wing] = Hud.GOLD
		by_any[_commander.name] = Hud.GOLD
	for part: Node in [field, army, effects, hud]:
		add_child(part)
	field.build(welcome, quality)
	army.build(welcome, field, quality)
	effects.build(field, army, welcome, by_wing)
	hud.build(welcome, by_any)
	hud.order_given.connect(func(text: String) -> void: link.send({"order": text}))
	hud.officer_clicked.connect(_look_at_officer)
	if welcome.get("first_person", false):
		_world.sky = Mist.sky()
		_sun.light_energy = 1.1  # it only just gets through
		ride = FirstPerson.new()
		add_child(ride)
		ride.build(self, welcome)


func _process(delta: float) -> void:
	if Engine.get_process_frames() % 30 == 0:
		get_window().title = "OpenField - %d fps" % Engine.get_frames_per_second()
	for message in link.receive():
		match message.type:
			"welcome":
				_build(message)
			"step":
				steps.append(message)
			"log":
				hud.add_lines(message.log)
	if link.is_lost() and not _over:
		if shown:
			_over = true
			hud.show_ending("Disconnected", "The battle program stopped. See its terminal for why.")
		else:
			get_tree().quit(1)
	if shown.is_empty() and steps.is_empty():
		return
	_play(delta)
	_move_camera(delta)
	if ride:
		ride.show_at(delta)
	army.show_at(share, delta, camera.position)
	field.show_at(camera)
	effects.show_at(shown, delta, camera.position)
	_show_tags()


## Moves between the last two steps at the speed they were made, and a little
## faster whenever more than one is waiting. A computer too slow for that skips
## ahead, so what you see is never far behind the battle.
func _play(delta: float) -> void:
	if shown:
		share += delta * shown.speed / _step_seconds * (1.0 + 0.15 * maxi(0, steps.size() - 1))
	while steps and (share >= 1.0 or steps.size() > MOST_WAITING):
		share = maxf(0.0, share - 1.0) if shown else 0.0
		shown = steps.pop_front()
		army.clock_scale = clampf(sqrt(shown.speed), 0.8, 2.2)
		var table := Marshalls.base64_to_raw(shown.soldiers).to_float32_array()
		army.step(table, _step_seconds)
		field.trample(table)
		effects.step(shown, _step_seconds / shown.speed)
		hud.step(shown)
		if ride:
			ride.step(shown, table)
		if shown.result != null and not _over:
			_finish()
	share = minf(share, 1.0)


func _finish() -> void:
	_over = true
	var left: Array = shown.fighting
	hud.show_ending(
		String(shown.result).capitalize(),
		"You kept %d men fighting, the enemy %d.\nTheir plan: %s." % [left[0], left[1], shown.enemy_plan]
	)
	if shown.result != "draw":
		army.cheer(0 if shown.result == "victory" else 1)


# -- camera --------------------------------------------------------------------


func _move_camera(delta: float) -> void:
	var ease_in := 1.0 - exp(-delta * 9.0)
	for key: String in view:
		_seen[key] = lerp(_seen[key], view[key], ease_in)
	var back := Vector3(sin(_seen.turn) * cos(_seen.tilt), sin(_seen.tilt), cos(_seen.turn) * cos(_seen.tilt))
	var focus: Vector3 = _seen.focus
	focus.y = maxf(0.0, field.height(-focus.z, -focus.x))
	camera.position = focus + back * _seen.far
	var ground := field.height(-camera.position.z, -camera.position.x)
	camera.position.y = maxf(camera.position.y, ground + 2.0)
	camera.look_at(focus + Vector3.UP)
	# Leave room for the panel: the middle of the view is the middle of the map.
	var size := get_viewport().get_visible_rect().size
	camera.h_offset = tan(deg_to_rad(camera.fov / 2)) * _seen.far * Hud.WIDTH / size.y


func _look_at_officer(index: int) -> void:
	if ride and ride.mode != FirstPerson.PLANNING:
		return
	var post: Dictionary = shown.posts[index]
	view.focus = Vector3(-post.y, 0, -post.x)
	view.far = 48.0
	view.tilt = 0.42


func _unhandled_input(event: InputEvent) -> void:
	if ride and ride.take_mouse(event):
		return
	if event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			view.far = maxf(FAR_RANGE.x, view.far * 0.88)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			view.far = minf(FAR_RANGE.y, view.far / 0.88)
	elif event is InputEventMouseMotion:
		if event.button_mask & MOUSE_BUTTON_MASK_LEFT:
			var pull: Vector2 = event.relative * view.far * 0.0011
			var moved := Vector3(-pull.x, 0, -pull.y).rotated(Vector3.UP, view.turn)
			view.focus = (view.focus + moved).clamp(Vector3(-230, 0, -340), Vector3(230, 0, 150))
		elif event.button_mask & MOUSE_BUTTON_MASK_RIGHT:
			view.turn -= event.relative.x * 0.006
			view.tilt = clampf(view.tilt + event.relative.y * 0.005, TILT_RANGE.x, TILT_RANGE.y)


func _input(event: InputEvent) -> void:
	# Before the order box sees them: it always has the keyboard.
	if not (event is InputEventKey and event.pressed):
		return
	if ride and ride.take_key(event):
		get_viewport().set_input_as_handled()
		return
	match event.keycode:
		KEY_ESCAPE:
			get_tree().quit()
		KEY_HOME:
			view = home.duplicate()
			view.turn = roundf(_seen.turn / TAU) * TAU
		KEY_PAGEUP, KEY_PAGEDOWN:
			if shown:
				var at := SPEEDS.find(shown.speed)
				var step := 1 if event.keycode == KEY_PAGEUP else -1
				link.send({"speed": SPEEDS[clampi((at if at >= 0 else 2) + step, 0, 3)]})
		_:
			return
	get_viewport().set_input_as_handled()


# -- names over the field ------------------------------------------------------


func _show_tags() -> void:
	var tags: Array[Dictionary] = []
	for i in shown.posts.size():
		var post: Dictionary = shown.posts[i]
		if post.men > 0 and (not ride or ride.names(post)):
			# From the saddle he judges their strength by eye.
			var strength: float = -1.0 if ride and ride.mode != FirstPerson.PLANNING else post.men / post.total
			_tag(tags, post.x, post.y, 9.0, _officers[i].name, OFFICER_COLORS[i].lightened(0.25), strength)
	var commander := effects.commander()
	if commander and (not ride or ride.names({"x": commander.spot.x, "y": commander.spot.y})):
		_tag(tags, commander.spot.x, commander.spot.y, 5.5, _commander.name, Hud.GOLD.lightened(0.35), -1.0)
	for enemy: Dictionary in shown.enemies:
		if enemy.men > 0:
			_tag(tags, enemy.x, enemy.y, 9.0, "", Color("5b8ee0"), enemy.men / enemy.total)
	if ride:
		if ride.mode != FirstPerson.PLANNING:
			hud.show_tags(tags)
			return
		_tag(tags, ride.general.spot.x, ride.general.spot.y, 5.0, "You", Color.WHITE, -1.0)
	for place: Dictionary in _places:
		_tag(tags, place.x, place.y, 0.5, String(place.name).capitalize(), Color.WHITE, -1.0)
	hud.show_tags(tags)


func _tag(tags: Array[Dictionary], x: float, y: float, above: float, text: String, color: Color, strength: float) -> void:
	var spot := field.at(x, y, above)
	if not camera.is_position_behind(spot):
		tags.append({"at": camera.unproject_position(spot), "text": text, "color": color, "share": strength})
