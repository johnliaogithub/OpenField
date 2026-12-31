class_name Plants
extends RefCounted
## Trees and rocks made in code: a few dozen triangles each, coloured by
## vertex. Every one stands on y = 0.


static func paint() -> StandardMaterial3D:
	var paint := StandardMaterial3D.new()
	paint.vertex_color_use_as_albedo = true
	paint.cull_mode = BaseMaterial3D.CULL_DISABLED
	paint.roughness = 1.0
	paint.metallic_specular = 0.1
	return paint


## A ragged pine. `bare` leaves only the broken limbs of a dead one.
static func pine(luck: RandomNumberGenerator, bare: bool) -> ArrayMesh:
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	var bark := Color(0.095, 0.074, 0.056) if not bare else Color(0.165, 0.145, 0.120)
	_limb(tool, Vector3.ZERO, Vector3(0.02, 0.8 if bare else 1.0, 0.01), 0.022, bark)
	if bare:
		for i in 11:
			var high := luck.randf_range(0.25, 0.75)
			var way := Vector3.FORWARD.rotated(Vector3.UP, i * 2.4)
			var root := Vector3(0.02 * high, high, 0)
			_limb(tool, root, root + (way + Vector3.UP * luck.randf_range(-0.2, 0.5)) * luck.randf_range(0.05, 0.19), 0.007, bark)
		return tool.commit()
	const TIERS := 9
	for tier in TIERS:
		var share := float(tier) / (TIERS - 1)
		var high := lerpf(0.20, 0.93, share)
		var reach := lerpf(0.21, 0.035, pow(share, 0.85))
		var limbs := 7 if tier < 6 else 5
		for i in limbs:
			if luck.randf() < 0.1:
				continue  # gaps, so no two sides look alike
			var turn := (i + luck.randf_range(-0.3, 0.3)) * TAU / limbs + tier * 0.7
			var out := Vector3(cos(turn), 0, sin(turn))
			var aside := Vector3(-out.z, 0, out.x) * reach * luck.randf_range(0.34, 0.5)
			var long := reach * luck.randf_range(0.7, 1.2)
			var top := Vector3(0, high + 0.05, 0)
			var tip := out * long + Vector3.UP * (high - long * luck.randf_range(0.25, 0.6))
			var middle := out * long * 0.55 + Vector3.UP * (high - 0.015)
			var deep := Color(0.034, 0.046, 0.026)
			var edge := Color(0.115, 0.138, 0.070) * luck.randf_range(0.7, 1.15)
			var facing := (out + Vector3.UP * 0.8).normalized()
			for corner: Array in [
				[top, deep], [middle + aside, edge], [tip, edge], [top, deep], [tip, edge], [middle - aside, edge]
			]:
				tool.set_normal(facing)
				tool.set_color(corner[1])
				tool.add_vertex(corner[0])
	return tool.commit()


static func _limb(tool: SurfaceTool, from: Vector3, to: Vector3, thick: float, color: Color) -> void:
	var along := (to - from).normalized()
	var side := along.cross(Vector3(0.3, 0.2, 0.9)).normalized()
	for i in 4:
		var a := side.rotated(along, i * TAU / 4)
		var b := side.rotated(along, (i + 1) * TAU / 4)
		for corner: Array in [[from + a * thick, a], [from + b * thick, b], [to, (a + b).normalized()]]:
			tool.set_normal(corner[1])
			tool.set_color(color)
			tool.add_vertex(corner[0])


## A weathered boulder, half sunk in the ground.
static func rock(luck: RandomNumberGenerator) -> ArrayMesh:
	var ball := SphereMesh.new()
	ball.radial_segments = 9
	ball.rings = 5
	var arrays := ball.get_mesh_arrays()
	var rough := FastNoiseLite.new()
	rough.seed = luck.randi()
	rough.frequency = 1.1
	var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	tool.set_smooth_group(-1)  # hard edges
	for i: int in arrays[Mesh.ARRAY_INDEX]:
		var point := points[i] * (1.0 + 0.7 * rough.get_noise_3dv(points[i] * 1.6))
		point = point * Vector3(1.5, 1.0, 1.1) + Vector3.UP * 0.2
		tool.set_color(Color(0.230, 0.220, 0.195) * lerpf(0.45, 1.1, clampf(point.y * 1.6, 0, 1)))
		tool.add_vertex(point)
	tool.generate_normals()
	return tool.commit()
