class_name Troops
extends RefCounted
## The kinds of soldier there are: which model each uses, and which of its clips
## for what. army.gd plays them; the battle decides everything else.
##
## The battle may name each man's kind (`troops` in its welcome message, see
## docs/sessions.md). A name that isn't listed for his army means an ordinary man.

const ROMAN: Array[String] = ["legionary", "archer", "triarius", "cavalry"]
const LOOSED_S := 0.65  # into "loose", when the arrow goes (RELEASED in bake_archer.gd)
## Which gait suits which speed, in metres a second, fastest first.
const ON_FOOT := [[2.6, "run"], [1.9, "jog"], [0.25, "walk"]]
const MOUNTED := [[5.5, "run"], [2.2, "jog"], [0.25, "walk"]]
## Played to the end, then something else is chosen. The rest loop.
const ONCE: Array[String] = [
	"fall", "throw", "loose", "stagger", "thrust", "plunge", "jab", "slash", "bash", "spear_high", "spear_low", "rear",
]
## moves: how he stands and moves, by what's in his hands (Army.PILUM, SWORD,
##   LOWERED: at first, with an enemy about, and once it's quiet again).
## blows: what he does in a fight, picked at random. missile: how he shoots.
## paces: metres a second at which the feet in each move don't slide.
const KINDS := {
	"legionary": {
		"model": "res://art/soldiers/legionary.res", "gaits": ON_FOOT, "missile": "throw",
		"moves": [
			{"stand": "idle", "walk": "walk", "jog": "jog", "run": "run", "flee": "flee", "winded": "winded"},
			{"stand": "ready", "walk": "advance", "jog": "jog_sword", "run": "charge", "flee": "flee_sword", "winded": "winded_sword"},
			{"stand": "rest", "walk": "stroll", "jog": "jog_sword", "run": "jog_sword", "flee": "flee_sword", "winded": "winded_sword"},
		],
		"blows": ["thrust", "plunge", "jab", "thrust", "bash", "ready"],
		"paces": {"walk": 1.4, "jog": 2.5, "run": 2.5, "flee": 4.1},
	},
	"archer": {
		"model": "res://art/soldiers/archer.res", "gaits": ON_FOOT, "missile": "loose",
		"moves": [
			{"stand": "idle", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
			{"stand": "nocked", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
			{"stand": "idle", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
		],
		"blows": ["thrust", "plunge", "thrust", "ready"],
		"paces": {"walk": 1.4, "jog": 2.5, "run": 2.5, "flee": 4.1},
	},
	"triarius": {  # he waits on one knee
		"model": "res://art/soldiers/triarius.res", "gaits": ON_FOOT, "missile": "spear_high",
		"moves": [
			{"stand": "kneel", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
			{"stand": "ready", "walk": "advance", "jog": "jog", "run": "charge", "flee": "flee", "winded": "winded"},
			{"stand": "kneel", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
		],
		"blows": ["spear_high", "spear_low", "spear_high", "bash", "ready"],
		"paces": {"walk": 1.4, "jog": 2.5, "run": 2.5, "flee": 4.1},
	},
	"triarius officer": {  # he doesn't
		"model": "res://art/soldiers/triarius.res", "gaits": ON_FOOT, "missile": "spear_high",
		"moves": [
			{"stand": "idle", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
			{"stand": "ready", "walk": "advance", "jog": "jog", "run": "charge", "flee": "flee", "winded": "winded"},
			{"stand": "idle", "walk": "walk", "jog": "jog", "run": "jog", "flee": "flee", "winded": "winded"},
		],
		"blows": ["spear_high", "spear_low", "spear_high", "bash", "ready"],
		"paces": {"walk": 1.4, "jog": 2.5, "run": 2.5, "flee": 4.1},
	},
	"cavalry": {  # a jog is a trot or canter, a run a gallop
		"model": "res://art/soldiers/cavalry.res", "gaits": MOUNTED, "missile": "spear_high",
		"moves": [
			{"stand": "idle", "walk": "walk", "jog": "trot", "run": "gallop", "flee": "flee", "winded": "winded"},
			{"stand": "ready", "walk": "advance", "jog": "canter", "run": "charge", "flee": "flee", "winded": "winded"},
			{"stand": "idle", "walk": "walk", "jog": "trot", "run": "gallop", "flee": "flee", "winded": "winded"},
		],
		"blows": [
			"spear_high", "spear_low", "spear_high", "spear_low", "spear_high", "spear_low", "ready",
			"spear_high", "spear_low", "spear_high", "spear_low", "spear_high", "spear_low", "ready", "rear",
		],
		"paces": {"walk": 1.38, "jog": 3.55, "run": 8.3, "flee": 8.3},
	},
	# A tribesman's weapon never leaves his hand: it's only raised or not.
	"axeman": {
		"model": "res://art/soldiers/viking.res", "gaits": ON_FOOT, "missile": "slash", "starts": 2,
		"moves": [
			{},
			{"stand": "ready", "walk": "advance", "jog": "run", "run": "charge", "flee": "flee", "winded": "winded"},
			{"stand": "idle", "walk": "walk", "jog": "run", "run": "charge", "flee": "flee", "winded": "winded"},
		],
		"blows": ["slash", "slash", "slash", "bash", "ready"],
		"paces": {"walk": 1.35, "jog": 2.8, "run": 2.8, "flee": 2.8},
	},
	"spearman": {
		"model": "res://art/soldiers/viking.res", "gaits": ON_FOOT, "missile": "spear_high", "starts": 2,
		"moves": [
			{},
			{"stand": "spear_ready", "walk": "advance", "jog": "run", "run": "spear_charge", "flee": "flee", "winded": "spear_winded"},
			{"stand": "idle", "walk": "walk", "jog": "run", "run": "spear_charge", "flee": "flee", "winded": "spear_winded"},
		],
		"blows": ["spear_low", "spear_high", "spear_low", "bash", "spear_ready"],
		"paces": {"walk": 1.35, "jog": 2.8, "run": 2.8, "flee": 2.8},
	},
}


static func wears(parts: Array) -> int:
	var kind := 0
	for part: int in parts:
		kind |= 1 << (part - 1)
	return kind


## His kind and what he wears. `place`: his number in the Century; the first stands
## at the front corner.
static func member(tribal: bool, name: String, place: int) -> Array:
	const Part := SoldierModel.Part
	var luck := randf()
	if tribal:
		var spear := luck < 0.5
		var parts := [Part.SPEAR if spear else Part.AXE]
		if randf() < 0.6:
			parts.append(Part.HELMET)
		if randf() < 0.55:
			parts.append(Part.FUR)
		return ["spearman" if spear else "axeman", wears(parts)]
	match name:
		"archer":
			if place == 0:
				return [name, wears([Part.HELMET, Part.CLOAK])]
			return [name, 0 if luck < 0.1 else wears([Part.HELMET])]
		"triarius":
			if place == 0:
				return ["triarius officer", wears([Part.HELMET, Part.CREST_WIDE, Part.CLOAK])]
			if place == 1:
				return [name, wears([Part.HELMET, Part.CREST_LONG])]
			return [name, wears([Part.HELMET]) if luck < 0.15 else wears([Part.HELMET, Part.PLUMES])]
		"cavalry":  # a cloak would hang through the horse
			return [name, wears([Part.HELMET, Part.CREST_LONG]) if place == 0 or luck < 0.06 else wears([Part.HELMET])]
	if place == 0:
		return ["legionary", wears([Part.HELMET, Part.CREST_WIDE, Part.CLOAK])]  # the centurion
	if place == 1:
		return ["legionary", wears([Part.HELMET, Part.CREST_LONG])]  # his optio
	if luck < 0.08:
		return ["legionary", 0]  # bare-headed
	return ["legionary", wears([Part.HELMET, Part.CREST_LONG]) if luck < 0.12 else wears([Part.HELMET])]
