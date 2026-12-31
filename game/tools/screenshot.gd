extends SceneTree
## Saves pictures of a running battle. Started by scripts/screenshot_3d.py.


func _initialize() -> void:
	root.unfocusable = true  # someone may be typing in another window
	var options := {}
	for word in OS.get_cmdline_user_args():
		var parts := word.trim_prefix("--").split("=")
		options[parts[0]] = parts[1]
	var game: Node = load("res://main.tscn").instantiate()
	root.add_child(game)
	_run(game, options)


func _run(game: Node, options: Dictionary) -> void:
	while game.shown.is_empty():
		await process_frame
	for moment: String in options.at.split(","):
		while game.shown.time < float(moment) and game.shown.result == null:
			await process_frame
		var fight := _fight(game.shown)
		var views := {
			"wide": {"focus": fight, "turn": 0.0, "tilt": 0.6, "far": 130.0},
			"close": {"focus": fight, "turn": 0.7, "tilt": 0.3, "far": 14.0},
		}
		for name: String in views:
			game.view = views[name]
			game._seen = views[name].duplicate()
			for frame in 3:
				await process_frame
			await RenderingServer.frame_post_draw
			var path := "%s/%s_%s.png" % [options.out, moment, name]
			root.get_texture().get_image().save_png(path)
			print(path)
	quit()


## Where the officer nearest to an enemy is, in Godot's directions.
func _fight(step: Dictionary) -> Vector3:
	var best := INF
	var spot := Vector3.ZERO
	for post: Dictionary in step.posts:
		for enemy: Dictionary in step.enemies:
			var gap := Vector2(post.x - enemy.x, post.y - enemy.y).length()
			if post.men > 0 and enemy.men > 0 and gap < best:
				best = gap
				# A wing's middle is the gap between its two Centuries: aim beside it.
				spot = Vector3(-(post.y + enemy.y) / 2 - 8.0, 0, -(post.x + enemy.x) / 2)
	return spot
