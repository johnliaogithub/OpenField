class_name SoldierModel
extends Resource
## A man or horse ready to be drawn by the thousand. Made by tools/bake_*.gd.

## What a triangle belongs to. BODY is always drawn; each man chooses the rest.
## No model has both FUR and PLUMES, so they share a number: there are only seven.
enum Part { BODY, HELMET, CREST_LONG, CREST_WIDE, CLOAK, FUR, AXE, SPEAR, PLUMES = 5 }
## What it's made of, so each man's can be coloured differently.
enum Stuff { PLAIN, CLOTH, BOARD, BOARD_BACK, SKIN, HAIR, ARMOUR, METAL, LEGS, MAIL }

@export var meshes: Array[ArrayMesh]  # from most to least detailed
@export var poses: Image  # one row per frame, three texels per bone
@export var skin: Image
@export var clips: Dictionary  # name -> [first row, frame count]
@export var seat: PackedVector3Array  # a horse's back, one per row of `poses`
@export var mounted := false  # its first surface is a horse, its second the man
