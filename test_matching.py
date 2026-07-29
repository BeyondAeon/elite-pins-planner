"""Quick sanity checks for matching.py. Run: python test_matching.py"""

import os

import matching


def test_eligible_engineers_filters_by_grade():
    engineers = [
        {"name": "A", "blueprints": [{"module": "X", "max_grade": 5}]},
        {"name": "B", "blueprints": [{"module": "X", "max_grade": 2}]},
    ]
    idx = matching.build_module_index(engineers)
    assert matching.eligible_engineers(idx, "X", 5) == ["A"]
    assert matching.eligible_engineers(idx, "X", 2) == ["A", "B"]
    print("PASS: eligible_engineers_filters_by_grade")


def test_no_conflict_when_engineers_differ():
    engineers = [
        {"name": "A", "blueprints": [{"module": "X", "max_grade": 5}]},
        {"name": "B", "blueprints": [{"module": "Y", "max_grade": 3}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "X", "recipe": "Foo", "grade": 5, "engineer": "A", "done": False},
        {"module": "Y", "recipe": "Bar", "grade": 3, "engineer": "B", "done": False},
    ]
    result = matching.compute_plan(wishlist, idx)
    assert not any(r["conflict"] for r in result)
    assert not any(r["duplicate"] for r in result)
    print("PASS: no_conflict_when_engineers_differ")


def test_conflict_when_same_engineer_chosen_twice():
    engineers = [
        {"name": "Solo", "blueprints": [{"module": "X", "max_grade": 5}, {"module": "Y", "max_grade": 5}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "X", "recipe": "Foo", "grade": 5, "engineer": "Solo", "done": False},
        {"module": "Y", "recipe": "Bar", "grade": 5, "engineer": "Solo", "done": False},
    ]
    result = matching.compute_plan(wishlist, idx)
    assert result[0]["conflict"] is False, "first occurrence should win"
    assert result[1]["conflict"] is True
    assert "X (Foo) G5" in result[1]["conflict_with"]
    print("PASS: conflict_when_same_engineer_chosen_twice ->", result[1]["conflict_with"])


def test_done_item_always_wins_conflict_even_if_listed_second():
    engineers = [
        {"name": "Solo", "blueprints": [{"module": "X", "max_grade": 5}, {"module": "Y", "max_grade": 5}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "X", "recipe": "Foo", "grade": 5, "engineer": "Solo", "done": False},  # planned, listed first
        {"module": "Y", "recipe": "Bar", "grade": 5, "engineer": "Solo", "done": True},   # already pinned in-game
    ]
    result = matching.compute_plan(wishlist, idx)
    assert result[1]["conflict"] is False, "an already-pinned item must never be the one flagged"
    assert result[0]["conflict"] is True, "the merely-planned item must yield to reality"
    print("PASS: done_item_always_wins_conflict_even_if_listed_second")


def test_duplicate_still_reports_eligible_engineers():
    engineers = [
        {"name": "A", "blueprints": [{"module": "Thrusters", "max_grade": 5}]},
        {"name": "B", "blueprints": [{"module": "Thrusters", "max_grade": 5}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "Thrusters", "recipe": "Dirty", "grade": 5, "engineer": "A", "done": False},
        {"module": "Thrusters", "recipe": "Dirty", "grade": 5, "engineer": "B", "done": False},  # exact duplicate
    ]
    result = matching.compute_plan(wishlist, idx)
    assert result[1]["duplicate"] is True
    # Even though it's a duplicate, we should still be told who could offer it.
    assert result[1]["eligible"] == ["A", "B"]
    print("PASS: duplicate_still_reports_eligible_engineers ->", result[1]["eligible"])


def test_different_recipe_same_module_grade_is_not_a_duplicate():
    engineers = [
        {"name": "A", "blueprints": [{"module": "Thrusters", "max_grade": 5}]},
        {"name": "B", "blueprints": [{"module": "Thrusters", "max_grade": 5}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "Thrusters", "recipe": "Dirty", "grade": 5, "engineer": "A", "done": False},
        {"module": "Thrusters", "recipe": "Clean", "grade": 5, "engineer": "B", "done": False},
    ]
    result = matching.compute_plan(wishlist, idx)
    assert not any(r["duplicate"] for r in result)
    assert not any(r["conflict"] for r in result)
    print("PASS: different_recipe_same_module_grade_is_not_a_duplicate")


def test_max_grade_flag():
    engineers = [
        {"name": "A", "blueprints": [{"module": "Thrusters", "max_grade": 5}]},
        {"name": "B", "blueprints": [{"module": "Thrusters", "max_grade": 3}]},
    ]
    idx = matching.build_module_index(engineers)
    wishlist = [
        {"module": "Thrusters", "recipe": "Dirty", "grade": 5, "engineer": "A", "done": False},
        {"module": "Thrusters", "recipe": "Dirty", "grade": 3, "engineer": "B", "done": False},
    ]
    result = matching.compute_plan(wishlist, idx)
    assert result[0]["is_max_grade"] is True
    assert result[1]["is_max_grade"] is False
    print("PASS: max_grade_flag")


def test_blueprint_recipes_load():
    recipes = matching.load_blueprint_recipes()
    assert "Dirty" in recipes["Thrusters"]
    assert "Clean" in recipes["Thrusters"]
    print("PASS: blueprint_recipes_load -> Thrusters:", recipes["Thrusters"])


def test_module_availability_shrinks_and_can_hit_zero():
    engineers = [
        {"name": "OnlyOne", "blueprints": [{"module": "X", "max_grade": 5}]},
        {"name": "Other", "blueprints": [{"module": "Y", "max_grade": 3}]},
    ]
    idx = matching.build_module_index(engineers)

    empty = matching.module_availability([], idx)
    assert empty["X"]["available_grade"] == 5
    assert empty["X"]["free_engineers"] == 1

    # OnlyOne is X's only engineer. Once ANY plan item claims OnlyOne's pin
    # (even a second X item), there's no room left for another X addition -
    # only one pin per engineer, full stop.
    wishlist = [{"module": "X", "recipe": "Standard", "grade": 5, "engineer": "OnlyOne", "done": False}]
    after = matching.module_availability(wishlist, idx)
    assert after["X"]["available_grade"] == 0, "X's only engineer is now committed, no room for another X pin"
    assert after["X"]["free_engineers"] == 0
    assert after["X"]["max_grade"] == 5, "max_grade is a fixed fact, unaffected by the plan"

    # A genuinely different module's only engineer being committed elsewhere
    # should also drop that module's availability to zero.
    engineers2 = [
        {"name": "Solo", "blueprints": [{"module": "A", "max_grade": 5}, {"module": "B", "max_grade": 5}]},
    ]
    idx2 = matching.build_module_index(engineers2)
    wishlist2 = [{"module": "A", "recipe": "Standard", "grade": 5, "engineer": "Solo", "done": False}]
    after2 = matching.module_availability(wishlist2, idx2)
    assert after2["B"]["available_grade"] == 0, "B's only engineer is committed to A"
    assert after2["B"]["max_grade"] == 5, "max_grade is a fixed fact, unaffected by the plan"
    print("PASS: module_availability_shrinks_and_can_hit_zero")


def test_sole_g5_sources():
    engineers = [
        {"name": "OnlyOne", "blueprints": [{"module": "X", "max_grade": 5}]},
        {"name": "AlsoX", "blueprints": [{"module": "X", "max_grade": 5}]},
        {"name": "SoloY", "blueprints": [{"module": "Y", "max_grade": 5}]},
        {"name": "CapsAt3", "blueprints": [{"module": "Z", "max_grade": 3}]},
    ]
    idx = matching.build_module_index(engineers)
    sole = matching.sole_g5_sources(idx)
    # X has two G5 providers -> neither is "sole"
    assert "OnlyOne" not in sole
    assert "AlsoX" not in sole
    # Y has exactly one G5 provider -> SoloY is sole for Y
    assert sole["SoloY"] == ["Y"]
    # Z never reaches G5 at all -> no one is a "sole G5 source" for it
    assert "CapsAt3" not in sole
    print("PASS: sole_g5_sources ->", sole)


def test_sole_g5_sources_on_real_data():
    engineers = matching.load_engineers()
    idx = matching.build_module_index(engineers)
    sole = matching.sole_g5_sources(idx)
    # Known from the data: Mel Brandon is the only one who reaches G5 on
    # Frame Shift Drive Interdictor (everyone else caps at G3/G4).
    assert "Frame Shift Drive Interdictor" in sole.get("Mel Brandon", [])
    print("PASS: sole_g5_sources_on_real_data -> Mel Brandon:", sole.get("Mel Brandon"))


def test_grouped_module_list_covers_every_module_with_no_leftovers():
    engineers = matching.load_engineers()
    idx = matching.build_module_index(engineers)
    order, categories = matching.load_module_categories()
    assert order == ["Core", "Optional", "Weapons", "Utility"]

    grouped = matching.grouped_module_list(idx, order, categories)
    group_names = [name for name, _ in grouped]
    assert "Other" not in group_names, "every real module should have an assigned category"
    assert group_names == order, "all four categories should be non-empty and in order"

    flattened = [m for _, mods in grouped for m in mods]
    assert sorted(flattened) == matching.all_modules(idx), "grouping must not drop or duplicate modules"
    assert len(flattened) == len(set(flattened)), "no module should appear in more than one group"
    print("PASS: grouped_module_list_covers_every_module_with_no_leftovers ->",
          {name: len(mods) for name, mods in grouped})


def test_grouped_module_list_falls_back_to_other_for_unknown_module():
    engineers = [{"name": "A", "blueprints": [{"module": "Mystery Widget", "max_grade": 5}]}]
    idx = matching.build_module_index(engineers)
    order, categories = matching.load_module_categories()
    grouped = matching.grouped_module_list(idx, order, categories)
    assert grouped == [("Other", ["Mystery Widget"])]
    print("PASS: grouped_module_list_falls_back_to_other_for_unknown_module")


def test_get_data_dir_windows_style():
    # Use os.path.join for the expected value too, rather than a hardcoded
    # backslash string - this test may run on a non-Windows host (where
    # os.path is posixpath, joining with "/"), and we're only checking the
    # directory *structure* ("<localappdata>/elitepins"), not literal
    # backslashes, which only appear when this actually runs on Windows.
    localappdata = "C:\\Users\\Test\\AppData\\Local"
    path = matching.get_data_dir(create=False, _is_windows=True, _localappdata=localappdata)
    assert path == os.path.join(localappdata, "elitepins"), path
    print("PASS: get_data_dir_windows_style ->", path)


def test_get_data_dir_windows_falls_back_without_localappdata():
    path = matching.get_data_dir(create=False, _is_windows=True, _localappdata="", _home="C:\\Users\\Test")
    assert path == os.path.join("C:\\Users\\Test", "AppData", "Local", "elitepins"), path
    print("PASS: get_data_dir_windows_falls_back_without_localappdata ->", path)


def test_get_data_dir_linux_style():
    path = matching.get_data_dir(create=False, _is_windows=False, _home="/home/test")
    assert path == "/home/test/.elitepins", path
    print("PASS: get_data_dir_linux_style ->", path)


def test_colonia_flag_on_real_data():
    engineers = matching.load_engineers()
    colonia = sorted(e["name"] for e in engineers if e.get("colonia"))
    expected = sorted(["Mel Brandon", "Marsha Hicks", "Etienne Dorn", "Petra Olmanova"])
    assert colonia == expected, f"expected {expected}, got {colonia}"
    print("PASS: colonia_flag_on_real_data ->", colonia)


def test_real_data_loads_and_engineer_options_are_valid():
    engineers = matching.load_engineers()
    assert len(engineers) == 25, f"expected 25 ship engineers, got {len(engineers)}"
    idx = matching.build_module_index(engineers)
    for module in matching.all_modules(idx):
        max_g = matching.max_grade_for_module(idx, module)
        for grade in range(1, max_g + 1):
            elig = matching.eligible_engineers(idx, module, grade)
            assert elig, f"{module} G{grade} should have at least one eligible engineer"
    print("PASS: real_data_loads_and_engineer_options_are_valid")


def test_merc_status_for_tags_and_untagged():
    merc_index = {
        "Module Reinforcement Package": {"Blast Resistant": "merc_only", "Lightweight": "compatible"},
    }
    assert matching.merc_status_for(merc_index, "Module Reinforcement Package", "Blast Resistant") == matching.MERC_ONLY
    assert matching.merc_status_for(merc_index, "Module Reinforcement Package", "Lightweight") == matching.MERC_COMPATIBLE
    # Anything not explicitly tagged (unknown module, or a known module's
    # untagged effect) is ordinary/non-Merc - i.e. None, not an error.
    assert matching.merc_status_for(merc_index, "Module Reinforcement Package", "Standard") is None
    assert matching.merc_status_for(merc_index, "Thrusters", "Dirty") is None
    print("PASS: merc_status_for_tags_and_untagged")


def test_module_has_merc_only():
    merc_index = {
        "Cargo Rack": {"Extended": "merc_only"},
        "Thrusters": {"Dirty": "compatible"},
    }
    assert matching.module_has_merc_only(merc_index, "Cargo Rack") is True
    assert matching.module_has_merc_only(merc_index, "Thrusters") is False
    assert matching.module_has_merc_only(merc_index, "Unknown Module") is False
    print("PASS: module_has_merc_only")


def test_load_merc_status_missing_file_returns_empty():
    # Sparse-by-design: a missing or malformed file just means "nothing
    # tagged yet", not a crash - the game update this tracks is brand new
    # and the data file is expected to start empty and fill in over time.
    assert matching.load_merc_status("/no/such/path.json") == {}
    print("PASS: load_merc_status_missing_file_returns_empty")


def test_real_merc_blueprints_file_loads():
    merc_index = matching.load_merc_status()
    assert isinstance(merc_index, dict)
    print("PASS: real_merc_blueprints_file_loads ->", merc_index)


if __name__ == "__main__":
    test_eligible_engineers_filters_by_grade()
    test_no_conflict_when_engineers_differ()
    test_conflict_when_same_engineer_chosen_twice()
    test_done_item_always_wins_conflict_even_if_listed_second()
    test_duplicate_still_reports_eligible_engineers()
    test_different_recipe_same_module_grade_is_not_a_duplicate()
    test_max_grade_flag()
    test_blueprint_recipes_load()
    test_module_availability_shrinks_and_can_hit_zero()
    test_sole_g5_sources()
    test_sole_g5_sources_on_real_data()
    test_grouped_module_list_covers_every_module_with_no_leftovers()
    test_grouped_module_list_falls_back_to_other_for_unknown_module()
    test_get_data_dir_windows_style()
    test_get_data_dir_windows_falls_back_without_localappdata()
    test_get_data_dir_linux_style()
    test_colonia_flag_on_real_data()
    test_real_data_loads_and_engineer_options_are_valid()
    test_merc_status_for_tags_and_untagged()
    test_module_has_merc_only()
    test_load_merc_status_missing_file_returns_empty()
    test_real_merc_blueprints_file_loads()
    print("\nAll tests passed.")
