class_name SoldierModel
extends Resource
## A soldier ready to be drawn by the thousand. Made by tools/bake_soldier.gd.

@export var meshes: Array[ArrayMesh]  # from most to least detailed
@export var poses: Image  # one row per frame, three texels per bone
@export var skin: Image
@export var clips: Dictionary  # name -> [first row, frame count]
