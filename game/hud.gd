class_name Hud
extends CanvasLayer
## The command panel, and the name tags floating over the battlefield.

signal order_given(text: String)
signal officer_clicked(index: int)
signal begin_pressed

const WIDTH := 400
const FULL_CARDS := 3  # with more officers than this, each gets a smaller card
const INK := Color("3a2e20")
const FAINT := Color("84725a")
const PARCHMENT := Color("eee4cc")
const CARD := Color("f8f1de")
const GOLD := Color("be923a")
const RED := Color("b02622")
const GREEN := Color("4c7f34")
const NAMED := 3  # when more than this say yes to one order, each is only a letter
const BLUE := Color("2c589c")

var typed: LineEdit
var begin := Button.new()
var ending := CenterContainer.new()
var _colors := {}
var _serif := SystemFont.new()
var _clock := Label.new()
var _pace := Label.new()
var _balance := ProgressBar.new()
var _mine := Label.new()
var _theirs := Label.new()
var _cards: Array[Dictionary] = []
var _scroll := ScrollContainer.new()
var _following := true
var _messages := VBoxContainer.new()
var _tags := Control.new()
var _orders := {}  # line of the log -> {row: where the yeses go, names}
var _hints: Array[Label] = []
var _notice := Label.new()
var _tag_list: Array[Dictionary] = []


func build(welcome: Dictionary, colors: Dictionary) -> void:
	_colors = colors
	_serif.font_names = PackedStringArray(["P052", "Palatino Linotype", "Georgia", "DejaVu Serif"])
	_serif.font_weight = 700
	_tags.set_anchors_preset(Control.PRESET_FULL_RECT)
	_tags.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tags.draw.connect(_draw_tags)
	add_child(_tags)

	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", _box(PARCHMENT, GOLD, 0, 14))
	panel.mouse_force_pass_scroll_events = false  # or the wheel also zooms the map
	panel.anchor_left = 1.0
	panel.anchor_right = 1.0
	panel.anchor_bottom = 1.0
	panel.offset_left = -WIDTH
	add_child(panel)
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", 8)
	panel.add_child(column)
	_build_header(column)
	if welcome.get("commander"):
		var who := _label("%s commands your centurions" % welcome.commander.name, 15, GOLD.darkened(0.3), true)
		who.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		column.add_child(who)
	var cards := VBoxContainer.new()
	var small: bool = welcome.officers.size() > FULL_CARDS
	cards.add_theme_constant_override("separation", 4 if small else 8)
	column.add_child(cards)
	for officer: Dictionary in welcome.officers:
		_build_card(cards, officer, small)

	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_messages.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_messages.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_messages.alignment = BoxContainer.ALIGNMENT_END
	_scroll.add_child(_messages)
	column.add_child(_scroll)
	# Follow new messages, unless the player has scrolled up to read old ones.
	# The bar's range only grows once the new message has been laid out.
	var bar := _scroll.get_v_scroll_bar()
	bar.value_changed.connect(
		func(value: float) -> void: _following = value + bar.page >= bar.max_value - 4.0
	)
	bar.changed.connect(
		func() -> void:
			if _following:
				_scroll.scroll_vertical = int(bar.max_value)
	)

	typed = LineEdit.new()
	typed.placeholder_text = "Type an order, General..."
	typed.max_length = 200
	typed.custom_minimum_size.y = 46
	typed.add_theme_stylebox_override("normal", _box(Color("fffcf2"), GOLD, 8, 10))
	typed.add_theme_stylebox_override("focus", _box(Color("fffcf2"), GOLD, 8, 10))
	typed.add_theme_color_override("font_color", INK)
	typed.add_theme_color_override("font_placeholder_color", FAINT)
	typed.add_theme_color_override("caret_color", INK)
	typed.caret_blink = true
	typed.keep_editing_on_text_submit = true
	typed.text_submitted.connect(_on_submitted)
	column.add_child(typed)
	for i in 2:
		_hints.append(_label("", 12, FAINT))
		column.add_child(_hints[i])
	show_hints(["Drag: move   Right-drag: turn   Wheel: zoom", "PgUp/PgDn: speed   Home: reset view   Esc: quit"])
	typed.grab_focus()
	_build_begin()


## The button that ends the planning, and a line of advice in the same place.
func _build_begin() -> void:
	var holder := VBoxContainer.new()
	holder.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_WIDE)
	holder.grow_vertical = Control.GROW_DIRECTION_BEGIN
	holder.offset_right = -WIDTH
	holder.offset_bottom = -34
	holder.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(holder)
	begin.text = "Begin the battle"
	begin.visible = false
	begin.focus_mode = Control.FOCUS_NONE  # the order box keeps the keyboard
	begin.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	begin.add_theme_font_override("font", _serif)
	begin.add_theme_font_size_override("font_size", 28)
	for state: String in ["normal", "hover", "pressed"]:
		var look := _box(CARD if state == "hover" else PARCHMENT, GOLD, 8, 14)
		look.set_border_width_all(3)
		look.content_margin_left = 34
		look.content_margin_right = 34
		begin.add_theme_stylebox_override(state, look)
	for state: String in ["font_color", "font_hover_color", "font_pressed_color"]:
		begin.add_theme_color_override(state, RED if state == "font_hover_color" else INK)
	begin.pressed.connect(func() -> void: begin_pressed.emit())
	holder.add_child(begin)
	_style(_notice, 20, CARD)
	_notice.add_theme_constant_override("outline_size", 8)
	_notice.add_theme_color_override("font_outline_color", Color(0.1, 0.08, 0.05, 0.8))
	_notice.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_notice.mouse_filter = Control.MOUSE_FILTER_IGNORE
	holder.add_child(_notice)


func show_hints(lines: Array) -> void:
	for i in _hints.size():
		_hints[i].text = lines[i]


func show_notice(text: String) -> void:
	_notice.text = text
	_notice.visible = text != ""


## Whether the order box has the keyboard, or at least can be clicked.
func let_write(now: bool, on_click: bool) -> void:
	typed.focus_mode = Control.FOCUS_ALL if now else Control.FOCUS_CLICK if on_click else Control.FOCUS_NONE
	if now:
		typed.grab_focus()
		typed.edit()
	else:
		typed.release_focus()


func _on_submitted(text: String) -> void:
	typed.clear()
	if text.strip_edges():
		order_given.emit(text.strip_edges())


func _box(fill: Color, edge: Color, radius: int, margin: int) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = fill
	box.border_color = edge
	box.set_border_width_all(1 if radius else 0)
	box.border_width_left = 1 if radius else 3
	box.set_corner_radius_all(radius)
	box.set_content_margin_all(margin)
	return box


func _label(text: String, size: int, color: Color, serif := false) -> Label:
	var label := Label.new()
	label.text = text
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_style(label, size, color, serif)
	return label


func _style(label: Label, size: int, color: Color, serif := false) -> void:
	label.add_theme_font_size_override("font_size", size)
	label.add_theme_color_override("font_color", color)
	if serif:
		label.add_theme_font_override("font", _serif)


func _bar(color: Color, tall: int) -> ProgressBar:
	var bar := ProgressBar.new()
	bar.show_percentage = false
	bar.max_value = 1.0
	bar.step = 0.0
	bar.custom_minimum_size.y = tall
	bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fill(bar, color, Color("ccbc98"))
	return bar


func _fill(bar: ProgressBar, color: Color, behind: Color) -> void:
	for look: Array in [["fill", color], ["background", behind]]:
		var box := StyleBoxFlat.new()
		box.bg_color = look[1]
		box.set_corner_radius_all(3)
		bar.add_theme_stylebox_override(look[0], box)


func _pair(left: Label, right: Label) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	left.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(left)
	row.add_child(right)
	return row


func _stack(parts: Array[Control]) -> VBoxContainer:
	var body := VBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 2)
	body.mouse_filter = Control.MOUSE_FILTER_IGNORE
	for part in parts:
		body.add_child(part)
	return body


func _build_header(column: VBoxContainer) -> void:
	_style(_clock, 24, INK, true)
	_style(_pace, 14, FAINT)
	_style(_mine, 14, RED)
	_style(_theirs, 14, BLUE)
	column.add_child(_pair(_clock, _pace))
	_balance = _bar(RED, 10)
	_fill(_balance, RED, BLUE)
	column.add_child(_balance)
	column.add_child(_pair(_mine, _theirs))


func _build_card(column: VBoxContainer, officer: Dictionary, small: bool) -> void:
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", _box(CARD, Color("ccbc98"), 8, 5 if small else 10))
	card.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	card.tooltip_text = "Click to look at %s" % officer.name
	var index := _cards.size()
	card.gui_input.connect(
		func(event: InputEvent) -> void:
			if event is InputEventMouseButton and event.pressed and event.button_index == 1:
				officer_clicked.emit(index)
	)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(row)
	var medal := PanelContainer.new()
	var round_box := _box(_colors[officer.wing], GOLD, 24, 0)
	round_box.set_border_width_all(2)
	medal.add_theme_stylebox_override("panel", round_box)
	medal.custom_minimum_size = Vector2.ONE * (32 if small else 48)
	medal.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	medal.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var letter := _label(officer.name[0], 17 if small else 25, CARD, true)
	letter.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	medal.add_child(letter)
	row.add_child(medal)
	var doing := _label("", 13 if small else 15, INK)
	var men := _label("", 11 if small else 12, FAINT)
	var strength := _bar(RED, 5)
	var spirits := _bar(RED, 5)
	var bars := HBoxContainer.new()
	bars.add_theme_constant_override("separation", 12)
	bars.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bars.add_child(strength)
	bars.add_child(spirits)
	if small:
		# Who he is and how many he has, beside what he's doing and the two bars.
		var who := _stack([_label(officer.name, 15, INK, true), men])
		who.custom_minimum_size.x = 102
		who.size_flags_horizontal = Control.SIZE_FILL
		doing.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		bars.size_flags_vertical = Control.SIZE_EXPAND | Control.SIZE_SHRINK_CENTER
		row.add_child(who)
		row.add_child(_stack([doing, bars]))
	else:
		var spirit_name := _label("spirits", 12, FAINT)
		spirit_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(_stack([
			_pair(_label(officer.name, 19, INK, true), _label(officer.wing, 13, FAINT)),
			doing, _pair(men, spirit_name), bars,
		]))
	column.add_child(card)
	_cards.append({"small": small, "name": officer.name, "doing": doing, "men": men, "strength": strength, "spirits": spirits, "card": card})


func step(message: Dictionary) -> void:
	var seconds := int(message.time)
	_clock.text = "%d:%02d" % [seconds / 60, seconds % 60]
	_pace.text = "speed %sx" % String.num(message.speed, 1).trim_suffix(".0")
	var foes: Variant = message.fighting[1]  # null while he can only guess
	_balance.visible = foes != null
	_theirs.text = "" if foes == null else "%d Enemy" % foes
	_mine.text = "You %d" % message.fighting[0]
	if foes == null:
		_mine.text += " men, by the last reports"
	else:
		_balance.value = message.fighting[0] / maxf(1, message.fighting[0] + foes)
	if message.get("planning", false):
		_pace.text = "before the battle"
	for i in _cards.size():
		var post: Dictionary = message.posts[i]
		var card := _cards[i]
		card.doing.text = post.doing + ("..." if post.doing == "Deciding" else "")
		card.men.text = "%d men" % post.men
		card.card.modulate.a = 1.0
		if not post.get("seen", true):
			card.men.text += ", " + _age(post.get("reported_at"), message.time)
			card.card.modulate.a = 0.8
		if post.men == 0:
			card.doing.text = "His men are gone"
			card.card.modulate.a = 0.55
		if card.small:  # the order may not fit, and there's no room to name the bars
			card.card.tooltip_text = "%s. Bars: men left, spirits.\nClick to look at %s" % [card.doing.text, card.name]
		_meter(card.strength, post.men / maxf(1, post.total))
		_meter(card.spirits, post.spirits if post.men else 0.0)
	add_lines(message.log)
	for yes: Dictionary in message.get("confirmed", []):
		_confirm(int(yes.line), yes.name)


func _age(then: Variant, now: float) -> String:
	if then == null:
		return "no report yet"
	var seconds := int(maxf(0.0, now - then))
	return "%d s ago" % seconds if seconds < 100 else "%d min ago" % roundi(seconds / 60.0)


func _meter(bar: ProgressBar, value: float) -> void:
	bar.value = value
	var color := Color("628e42") if value > 0.66 else Color("d4982c") if value > 0.35 else Color("c43e2c")
	(bar.get_theme_stylebox("fill") as StyleBoxFlat).bg_color = color


func _sentence(text: String) -> String:
	return text.left(1).to_upper() + text.substr(1).replace("_", " ")


func add_lines(lines: Array) -> void:
	for line: Dictionary in lines:
		var mine: bool = line.speaker == "You"
		var color: Color = RED if mine else _colors.get(line.speaker, FAINT)
		var bubble := PanelContainer.new()
		var look := _box(Color("f6e0ce") if mine else CARD, color, 7, 9)
		look.set_border_width_all(0)
		look.set_corner_radius_all(3)
		if mine:
			look.border_width_right = 4
		else:
			look.border_width_left = 4
		bubble.add_theme_stylebox_override("panel", look)
		var body := VBoxContainer.new()
		body.add_theme_constant_override("separation", 1)
		bubble.add_child(body)
		var seconds := int(line.time)
		var stamp := _label("%d:%02d" % [seconds / 60, seconds % 60], 12, FAINT)
		var heading := _pair(_label(line.speaker, 13, color), stamp)
		body.add_child(heading)
		if mine:
			var row := HBoxContainer.new()
			row.add_theme_constant_override("separation", 5)
			row.mouse_filter = Control.MOUSE_FILTER_IGNORE
			heading.add_theme_constant_override("separation", 10)
			heading.add_child(row)
			heading.move_child(row, 1)
			_orders[int(line.line)] = {"row": row, "names": []}
		var words := _label(line.report, 15, INK)
		words.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		body.add_child(words)
		if line.action:
			var action := _label(_sentence(line.action), 12, FAINT)
			action.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			body.add_child(action)
		var margin := MarginContainer.new()
		margin.add_theme_constant_override("margin_left" if mine else "margin_right", 40)
		margin.add_child(bubble)
		_messages.add_child(margin)


## Someone says a plain yes to an order: a tick beside it, and who.
func _confirm(line: int, who: String) -> void:
	if not _orders.has(line) or who in _orders[line].names:
		return
	var row: HBoxContainer = _orders[line].row
	var names: Array = _orders[line].names
	names.append(who)
	for old in row.get_children():
		row.remove_child(old)
		old.queue_free()
	row.add_child(_tick())
	for name: String in names:
		row.add_child(_label(name if names.size() <= NAMED else name[0], 12, _colors.get(name, FAINT).darkened(0.25), true))


## Drawn, as not every computer's font has one.
func _tick() -> Control:
	var tick := Control.new()
	tick.custom_minimum_size = Vector2(12, 12)
	tick.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	tick.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tick.draw.connect(
		func() -> void: tick.draw_polyline([Vector2(1, 6.5), Vector2(4.5, 10), Vector2(11, 2)], GREEN, 2.2, true)
	)
	return tick


## Tags: {at: Vector2 on screen, text, color, share (strength, or below 0 for none)}
func show_tags(tags: Array[Dictionary]) -> void:
	_tag_list = tags
	_tags.queue_redraw()


func _draw_tags() -> void:
	var font := ThemeDB.fallback_font
	var taken: Array[Rect2] = []
	for tag in _tag_list:
		var size: int = tag.get("size", 15)
		var wide := font.get_string_size(tag.text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
		var has_bar: bool = tag.share >= 0.0
		var box := Rect2(tag.at - Vector2(maxf(wide + 14, 58) / 2, 24), Vector2(maxf(wide + 14, 58), 24))
		if has_bar:
			box.size.y = 28 if tag.text else 10
		for tries in 12:  # step aside for tags already drawn
			var hit := taken.filter(func(other: Rect2) -> bool: return other.intersects(box))
			if hit.is_empty():
				break
			box.position.y = hit[0].position.y - box.size.y - 2
		taken.append(box)
		if has_bar:
			_tags.draw_rect(box, Color(0.12, 0.09, 0.06, 0.72))
			var bar := Rect2(box.position + Vector2(4, box.size.y - 7), Vector2(box.size.x - 8, 4))
			_tags.draw_rect(bar, Color(0, 0, 0, 0.6))
			bar.size.x *= tag.share
			_tags.draw_rect(bar, tag.color)
		var foot := box.position + Vector2((box.size.x - wide) / 2, 17)
		if not has_bar:
			_tags.draw_string_outline(font, foot, tag.text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, 5, Color(0.1, 0.08, 0.05, 0.8))
		_tags.draw_string(font, foot, tag.text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color("fcf6e6"))


func show_ending(title: String, detail: String) -> void:
	var holder := ending
	holder.set_anchors_preset(Control.PRESET_FULL_RECT)
	holder.offset_right = -WIDTH
	holder.offset_bottom = -260
	holder.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var board := PanelContainer.new()
	var look := _box(PARCHMENT, GOLD, 10, 26)
	look.set_border_width_all(3)
	board.add_theme_stylebox_override("panel", look)
	holder.add_child(board)
	var body := VBoxContainer.new()
	board.add_child(body)
	var lines := [
		_label(title, 64, RED if title == "Victory" else INK, true),
		_label(detail, 17, INK),
		_label("Press Esc to leave the field", 14, FAINT),
	]
	for line: Label in lines:
		line.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		body.add_child(line)
	add_child(holder)
	typed.editable = false
	typed.placeholder_text = "The battle is over."
