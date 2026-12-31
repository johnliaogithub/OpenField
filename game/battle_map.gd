class_name BattleMap
extends Control
## The General's map (M). It shows ground only where he has been near enough to
## see it, and only the people in sight right now.

const GRAIN := 2.5  # metres per dot of the picture
const EDGE := 30.0  # metres drawn beyond where he can ride
const INK := Color("3a2e20")
const SIDES := [Color("a8201c"), Color("24508f")]
const FALLEN := Color(0.20, 0.13, 0.09, 0.55)

var _least := Vector2.ZERO  # battle x and y of the corner nearest home, on the right
var _most := Vector2.ZERO
var _size := Vector2i.ZERO
var _known: Image
var _known_picture: ImageTexture
var _sheet := TextureRect.new()
var _marks := Control.new()
var _places: Array
var _sides: Array
var _table := PackedFloat32Array()
var _general: General
var _sight := 0.0
var _marked := Vector2(INF, INF)


func build(welcome: Dictionary, field: Field, general: General) -> void:
	_places = welcome.places
	_sides = welcome.sides
	_general = general
	var bounds: Array = welcome.bounds
	_least = Vector2(bounds[0], bounds[2]) - Vector2.ONE * EDGE
	_most = Vector2(bounds[1], bounds[3]) + Vector2.ONE * EDGE
	_size = Vector2i(ceili((_most.y - _least.y) / GRAIN), ceili((_most.x - _least.x) / GRAIN))
	_known = Image.create_empty(_size.x, _size.y, false, Image.FORMAT_R8)
	_known_picture = ImageTexture.create_from_image(_known)
	_sheet.texture = ImageTexture.create_from_image(_draw_ground(field))
	_sheet.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_sheet.set_anchors_preset(PRESET_FULL_RECT)
	_sheet.mouse_filter = MOUSE_FILTER_IGNORE
	var paint := ShaderMaterial.new()
	paint.shader = preload("res://shaders/chart.gdshader")
	paint.set_shader_parameter("known", _known_picture)
	_sheet.material = paint
	add_child(_sheet)
	_marks.set_anchors_preset(PRESET_FULL_RECT)
	_marks.mouse_filter = MOUSE_FILTER_IGNORE
	_marks.draw.connect(_draw_marks)
	add_child(_marks)
	mouse_filter = MOUSE_FILTER_IGNORE
	visible = false


## Fits the map into the part of the window beside the panel.
func fit(room: Vector2) -> void:
	var scale_to := minf((room.x - 60.0) / _size.x, (room.y - 60.0) / _size.y)
	size = Vector2(_size) * scale_to
	position = (room - size) / 2.0


## Pixels of the picture, across and down. The enemy's side is at the top.
func _dot(x: float, y: float) -> Vector2:
	return Vector2(_most.y - y, _most.x - x) / GRAIN


func _draw_ground(field: Field) -> Image:
	var picture := Image.create_empty(_size.x, _size.y, false, Image.FORMAT_RGB8)
	var above := PackedFloat32Array()  # the row just drawn
	above.resize(_size.x)
	for row in _size.y:
		var x := _most.x - (row + 0.5) * GRAIN
		var before := 0.0
		for column in _size.x:
			var y := _most.y - (column + 0.5) * GRAIN
			var high := field.height(x, y)
			var color := Color(0.70, 0.66, 0.46)
			if field.river_distance(x, y) < 9.0:
				color = Color(0.36, 0.47, 0.50)
			elif row and column:
				# Lit from the top left, with a line every three metres of height.
				color = color.lightened(clampf((above[column] + before - 2.0 * high) * -0.10, -0.0, 0.25))
				color = color.darkened(clampf((above[column] + before - 2.0 * high) * 0.10, 0.0, 0.35))
				if high > 1.0 and int(high / 3.0) != int(before / 3.0) or int(high / 3.0) != int(above[column] / 3.0):
					color = color.darkened(0.3)
			picture.set_pixel(column, row, color)
			above[column] = high
			before = high
	var all := Rect2i(Vector2i.ZERO, _size)
	for tree in field.trees:
		picture.fill_rect(Rect2i(Vector2i(_dot(tree.x, tree.y)), Vector2i(2, 2)).intersection(all), Color(0.27, 0.32, 0.20))
	for solid in field.solids:
		var half := Vector2.ONE * maxf(1.0, solid.z / GRAIN)
		var box := Rect2i(Vector2i(_dot(solid.x, solid.y) - half), Vector2i(half * 2.0))
		picture.fill_rect(box.intersection(all), Color(0.33, 0.20, 0.13))
	return picture


## Battle x and y of the middle, and how far it can be seen from there.
func reveal(middle: Vector2, sight: float) -> void:
	if middle.distance_to(_marked) < 6.0:
		return
	_marked = middle
	var hub := _dot(middle.x, middle.y)
	var reach := sight / GRAIN
	for row in range(maxi(0, int(hub.y - reach)), mini(_size.y, int(hub.y + reach) + 1)):
		var half := sqrt(maxf(0.0, reach * reach - (row - hub.y) * (row - hub.y)))
		_fill_known(Rect2i(int(hub.x - half), row, int(half * 2.0), 1))
	_known_picture.update(_known)


func reveal_box(box: Rect2) -> void:
	var from := _dot(box.end.x, box.end.y)
	_fill_known(Rect2i(Vector2i(from), Vector2i(Vector2(box.size.y, box.size.x) / GRAIN)))
	_known_picture.update(_known)


func _fill_known(part: Rect2i) -> void:
	_known.fill_rect(part.intersection(Rect2i(Vector2i.ZERO, _size)), Color.WHITE)


## Four floats per man (x, y, state, facing). Python also sends men a little
## beyond `sight`, for the 3D view; they are left out here.
func step(table: PackedFloat32Array, sight: float) -> void:
	_table = table
	_sight = sight
	_marks.queue_redraw()


func _draw_marks() -> void:
	var grow := size.x / _size.x
	var man := Vector2.ONE * 2.6
	for fallen: bool in [true, false]:  # the living on top
		for i in _sides.size():
			var state := int(_table[i * 4 + 2])
			var there := Vector2(_table[i * 4], _table[i * 4 + 1])
			if state == Army.UNSEEN or (state == Army.DEAD) != fallen:
				continue
			if there.distance_to(_general.spot) < _sight:
				var spot := _dot(there.x, there.y) * grow
				_marks.draw_rect(Rect2(spot - man / 2, man), FALLEN if fallen else SIDES[_sides[i]])
	var font := ThemeDB.fallback_font
	for place: Dictionary in _places:
		var words := String(place.name).capitalize()
		var wide := font.get_string_size(words, HORIZONTAL_ALIGNMENT_LEFT, -1, 16).x
		var foot := _dot(place.x, place.y) * grow - Vector2(wide / 2, 0)
		_marks.draw_string_outline(font, foot, words, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, 6, Color("d8c9a2"))
		_marks.draw_string(font, foot, words, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, INK)
	var here := _dot(_general.spot.x, _general.spot.y) * grow
	var ahead := Vector2(-sin(_general.turn), -cos(_general.turn))
	var aside := Vector2(-ahead.y, ahead.x)
	var arrow := PackedVector2Array([here + ahead * 13, here - ahead * 8 + aside * 8, here - ahead * 4, here - ahead * 8 - aside * 8])
	_marks.draw_colored_polygon(arrow, Color("be923a"))
	arrow.append(arrow[0])
	_marks.draw_polyline(arrow, INK, 1.5, true)
	_marks.draw_rect(Rect2(Vector2.ZERO, size), INK, false, 3.0)
