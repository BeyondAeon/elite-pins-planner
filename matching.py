"""
Core logic for the Engineer Pin Planner.

Game rule being modelled: you may pin exactly ONE blueprint per engineer.
Once pinned, you can craft that blueprint remotely up to whatever grade
that engineer is able to reach for it. So if you want several different
blueprints and some of them are only offered by the same engineer(s),
you can only ever pin one of them there -- the rest become impossible
unless you free up that engineer's slot.

This tool is used for both PLANNING (what do I want, where could I pin
it) and TRACKING (what have I actually pinned in-game already). Each
wishlist item records which engineer *you* chose for it and whether
it's actually been pinned yet ("done"). Items already marked done are
treated as ground truth: if a planned item conflicts with something
you've actually pinned, the planned item is what needs to change, not
the other way round.

This module has no GUI dependencies so it can be tested/used on its own.
"""

import json
import os

DEFAULT_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "engineers.json")
DEFAULT_BLUEPRINTS_PATH = os.path.join(os.path.dirname(__file__), "data", "blueprints.json")
DEFAULT_CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "data", "module_categories.json")
DEFAULT_MERC_PATH = os.path.join(os.path.dirname(__file__), "data", "merc_blueprints.json")

MERC_COMPATIBLE = "compatible"
MERC_ONLY = "merc_only"

STANDARD_RECIPE = "Standard"
OTHER_CATEGORY = "Other"

APP_DIR_NAME = "elitepins"


def get_data_dir(create=True, _is_windows=None, _localappdata=None, _home=None):
    """
    Where the app's persistent user data (currently just wishlist.json)
    lives, kept separate from the installed application/source files:
        Windows: %LOCALAPPDATA%\\elitepins  (usually
                 C:\\Users\\<you>\\AppData\\Local\\elitepins)
        Linux/Mac: ~/.elitepins

    The `_is_windows`/`_localappdata`/`_home` params exist purely so this
    can be unit tested deterministically on any host OS - real callers
    should just use the defaults (they're inferred from the environment).
    """
    is_windows = _is_windows if _is_windows is not None else (os.name == "nt")
    home = _home if _home is not None else os.path.expanduser("~")

    if is_windows:
        base = _localappdata if _localappdata is not None else os.environ.get("LOCALAPPDATA")
        if not base:
            base = os.path.join(home, "AppData", "Local")
        path = os.path.join(base, APP_DIR_NAME)
    else:
        path = os.path.join(home, f".{APP_DIR_NAME}")

    if create:
        os.makedirs(path, exist_ok=True)
    return path


def load_engineers(path=DEFAULT_DATA_PATH):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["engineers"]


def load_blueprint_recipes(path=DEFAULT_BLUEPRINTS_PATH):
    """module name -> list of named blueprint effects (e.g. 'Dirty' for Thrusters)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["modules"]


def recipes_for_module(recipes_index, module):
    return recipes_index.get(module, [STANDARD_RECIPE])


def load_merc_status(path=DEFAULT_MERC_PATH):
    """
    module -> {effect: "compatible" | "merc_only"} for blueprints tied to
    the Merc Coin currency (added in the 2026-07-01 Operations update).
    Missing file or missing "modules" key just means "nothing tagged yet" -
    this is expected to start out sparse/empty and get filled in over time,
    not something to treat as an error.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data.get("modules", {})


def merc_status_for(merc_index, module, recipe):
    """"compatible", "merc_only", or None (ordinary, non-Merc blueprint)."""
    return merc_index.get(module, {}).get(recipe)


def module_has_merc_only(merc_index, module):
    """True if ANY of the module's tagged effects are Merc Coin only - used
    to flag the module itself (not just the specific effect) in the
    Blueprint dropdown."""
    return any(status == MERC_ONLY for status in merc_index.get(module, {}).values())


def load_module_categories(path=DEFAULT_CATEGORIES_PATH):
    """
    Returns (category_order, module -> category), where category_order is
    the display order for the groups (e.g. ["Core", "Optional", "Weapons",
    "Utility"]) and the dict maps every module to one of those names.
    """
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["order"], data["categories"]


def grouped_module_list(index, category_order, module_categories):
    """
    Every module from `index`, grouped by category in `category_order`
    and sorted alphabetically within each group. Any module missing from
    `module_categories` is bucketed under 'Other' at the end, so nothing
    silently disappears from the dropdown if the data files drift apart.

    Returns a list of (category_name, [modules...]) tuples, skipping any
    category that ends up with no modules in it.
    """
    groups = {cat: [] for cat in category_order}
    others = []
    for module in all_modules(index):
        cat = module_categories.get(module)
        if cat in groups:
            groups[cat].append(module)
        else:
            others.append(module)

    result = []
    for cat in category_order:
        if groups[cat]:
            result.append((cat, sorted(groups[cat])))
    if others:
        result.append((OTHER_CATEGORY, sorted(others)))
    return result


def build_module_index(engineers):
    """module name -> list of {"engineer", "max_grade", "colonia"}"""
    index = {}
    for eng in engineers:
        for bp in eng.get("blueprints", []):
            index.setdefault(bp["module"], []).append({
                "engineer": eng["name"],
                "max_grade": bp["max_grade"],
                "colonia": eng.get("colonia", False),
            })
    return index


def all_modules(index):
    return sorted(index.keys())


def max_grade_for_module(index, module):
    entries = index.get(module, [])
    return max((e["max_grade"] for e in entries), default=0)


def eligible_engineers(index, module, grade):
    """Engineers who could have this blueprint pinned and reach >= grade."""
    return sorted(e["engineer"] for e in index.get(module, []) if e["max_grade"] >= grade)


def sole_g5_sources(index):
    """
    Which engineers are the ONLY one who can reach grade 5 for some
    blueprint. These are the ones worth prioritising: if you don't pin
    that blueprint at them, you can never get it to G5 anywhere else.

    Returns dict: engineer name -> sorted list of modules for which
    they're the sole G5 source. Engineers with no such module are
    simply absent from the dict.
    """
    result = {}
    for module in all_modules(index):
        g5_providers = [e["engineer"] for e in index[module] if e["max_grade"] >= 5]
        if len(g5_providers) == 1:
            result.setdefault(g5_providers[0], []).append(module)
    for eng in result:
        result[eng].sort()
    return result


def item_recipe(item):
    return item.get("recipe") or STANDARD_RECIPE


def item_key(item):
    """Identity of *what* is wanted, ignoring which engineer it's pinned at."""
    return (item["module"], item_recipe(item), item["grade"])


def _label(item):
    return f"{item['module']} ({item_recipe(item)}) G{item['grade']}"


def compute_ownership(wishlist, index):
    """
    Works out, for the current list, which single row "owns" each
    engineer's pin slot. Returns (is_duplicate, engineer_owner):
        is_duplicate: list[bool] parallel to wishlist
        engineer_owner: dict engineer name -> winning row index

    Rows already marked "done" are ground truth and always win a
    conflict; among the rest, first occurrence in the list wins.
    Duplicate rows are excluded entirely (they don't hold a slot).
    """
    n = len(wishlist)

    seen = {}
    is_duplicate = [False] * n
    for i, item in enumerate(wishlist):
        key = item_key(item)
        if key in seen:
            is_duplicate[i] = True
        else:
            seen[key] = i

    engineer_owner = {}
    for i, item in enumerate(wishlist):
        if is_duplicate[i] or not item.get("engineer"):
            continue
        if item.get("done"):
            eng = item["engineer"]
            if eng not in engineer_owner or not wishlist[engineer_owner[eng]].get("done"):
                engineer_owner[eng] = i
    for i, item in enumerate(wishlist):
        if is_duplicate[i] or not item.get("engineer"):
            continue
        eng = item["engineer"]
        if eng not in engineer_owner:
            engineer_owner[eng] = i

    return is_duplicate, engineer_owner


def engineer_options_with_status(wishlist, index, item_index, module, grade):
    """
    For the "change engineer" picker: every engineer eligible for
    module/grade, tagged with whether picking them would be free or
    would conflict with something else already on the list (ignoring
    item_index's own current claim, since it's the row being edited).

    Returns a list of (engineer, status) tuples, status is either
    "free" or a description string of what's holding that engineer.
    """
    is_duplicate, engineer_owner = compute_ownership(wishlist, index)
    options = []
    for eng in eligible_engineers(index, module, grade):
        owner_idx = engineer_owner.get(eng)
        if owner_idx is None or owner_idx == item_index:
            options.append((eng, "free"))
        else:
            holder = wishlist[owner_idx]
            desc = _label(holder)
            if holder.get("done"):
                desc += " [Pinned]"
            options.append((eng, f"taken by {desc}"))
    return options


def module_availability(wishlist, index):
    """
    For every module, works out what's still obtainable given the
    engineers already committed elsewhere in the current plan.

    Returns dict: module -> {
        "max_grade": int - best grade obtainable anywhere, ignoring
            the current plan entirely (a fixed fact about the game),
        "available_grade": int - best grade still obtainable using
            only engineers NOT already committed to something on the
            list right now (0 if every engineer who offers this
            module is already taken by something else),
        "free_engineers": int - how many offering engineers are free,
        "total_engineers": int - how many engineers offer it at all,
    }
    """
    _, engineer_owner = compute_ownership(wishlist, index)
    used_engineers = set(engineer_owner.keys())

    result = {}
    for module in all_modules(index):
        entries = index[module]
        free_entries = [e for e in entries if e["engineer"] not in used_engineers]
        result[module] = {
            "max_grade": max(e["max_grade"] for e in entries),
            "available_grade": max((e["max_grade"] for e in free_entries), default=0),
            "free_engineers": len(free_entries),
            "total_engineers": len(entries),
        }
    return result


def compute_plan(wishlist, index):
    """
    wishlist: list of dicts with keys:
        module (str), grade (int), recipe (str, optional -> 'Standard'),
        engineer (str, optional -- the engineer YOU chose to pin it at),
        done (bool, optional -- already actually pinned in-game)

    Returns a list (same order/length as wishlist) of dicts:
        module, recipe, grade, engineer, done,
        is_max_grade (bool) - grade is the best obtainable anywhere,
        duplicate (bool) - an earlier row already wants this exact
            module+recipe+grade,
        conflict (bool) - the chosen engineer is already the (better)
            claim of a different row,
        conflict_with (str or None) - description of what's holding
            that engineer's slot, when conflict is True,
        eligible (list[str]) - every engineer who could offer this
            blueprint at this grade (regardless of anything else on
            the list) -- used to show alternatives and to let a
            duplicate/conflicting row still tell you who has it.
    """
    n = len(wishlist)
    is_duplicate, engineer_owner = compute_ownership(wishlist, index)

    results = []
    for i, item in enumerate(wishlist):
        module, grade = item["module"], item["grade"]
        engineer = item.get("engineer")
        conflict = bool(engineer) and not is_duplicate[i] and engineer_owner.get(engineer) != i
        conflict_with = None
        if conflict:
            conflict_with = _label(wishlist[engineer_owner[engineer]])

        results.append({
            "module": module,
            "recipe": item_recipe(item),
            "grade": grade,
            "engineer": engineer,
            "done": bool(item.get("done", False)),
            "is_max_grade": grade >= max_grade_for_module(index, module),
            "duplicate": is_duplicate[i],
            "conflict": conflict,
            "conflict_with": conflict_with,
            "eligible": eligible_engineers(index, module, grade),
        })
    return results


def load_wishlist(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_wishlist(path, wishlist):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(wishlist, f, indent=2)
