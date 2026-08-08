"""
Elite Dangerous - Engineer Pin Planner

Pick a blueprint, effect, grade, and which engineer to pin it at (only
engineers who actually offer that blueprint are selectable, and each
option shows whether it's free or already taken). Use it both to PLAN
pins you still want, and to TRACK ones you've already made in game (mark
them "Pinned"). Since each engineer only lets you pin ONE blueprint, the
app flags:
  - Duplicate: you've already added this exact blueprint+effect+grade.
  - Conflict: the engineer you picked is already claimed by another
    item on your list (an already-"Pinned" item always wins a conflict,
    since that one is real and can't be undone by the plan).

You can change your mind about which engineer to use for an existing
item at any time (double-click its "Pinned at" cell, or select it and
click "Change engineer...") to try and optimise your choices - the
picker shows you exactly what's free and what's already taken.

Run with:  python app.py
Your plan is saved automatically to a per-user data directory (not next to
this script) - see matching.get_data_dir() for exactly where.
"""

import csv
import os
import re
import shutil
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import matching


def _app_base_dir():
    """
    Directory to load bundled resources (data/*.json) from. Normally
    that's just next to this script - but when built into a standalone
    .exe with PyInstaller (see build.bat), the script doesn't live on
    disk as itself: bundled files are unpacked to a temp folder at
    runtime, reported via sys._MEIPASS. Falls back to the executable's
    own folder for other freezers that don't set _MEIPASS.
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


HERE = _app_base_dir()
DATA_PATH = os.path.join(HERE, "data", "engineers.json")
BLUEPRINTS_PATH = os.path.join(HERE, "data", "blueprints.json")
CATEGORIES_PATH = os.path.join(HERE, "data", "module_categories.json")
MERC_PATH = os.path.join(HERE, "data", "merc_blueprints.json")

# Where the plan actually lives: ~/.elitepins/wishlist.json on Linux/Mac,
# %LOCALAPPDATA%\elitepins\wishlist.json on Windows - kept separate from
# the app's own source/install location so it isn't source-controlled or
# lost/overwritten if the app itself gets reinstalled or updated.
WISHLIST_PATH = os.path.join(matching.get_data_dir(), "wishlist.json")
# Where earlier versions of this app used to save it, purely so we can
# migrate an existing plan across the first time this version runs.
LEGACY_WISHLIST_PATH = os.path.join(HERE, "wishlist.json")

NEW_ITEM_SENTINEL = -1  # "item index" used when there's no existing row yet (Add form)


class PlannerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Elite Dangerous - Engineer Pin Planner")
        self.geometry("1260x620")
        self.minsize(760, 440)

        self._migrate_legacy_wishlist()

        self.engineers = matching.load_engineers(DATA_PATH)
        self.index = matching.build_module_index(self.engineers)
        self.modules = matching.all_modules(self.index)
        self.recipes_index = matching.load_blueprint_recipes(BLUEPRINTS_PATH)
        self.merc_index = matching.load_merc_status(MERC_PATH)
        self.wishlist = matching.load_wishlist(WISHLIST_PATH)
        self.colonia_names = {e["name"] for e in self.engineers if e.get("colonia")}
        self.sole_g5 = matching.sole_g5_sources(self.index)

        self.category_order, self.module_categories = matching.load_module_categories(CATEGORIES_PATH)
        self.module_combo_values, self.module_dividers = self._build_module_dropdown_values(
            self.category_order, self.module_categories,
        )
        self.category_rank = {cat: i for i, cat in enumerate(self.category_order)}

        # display string -> {"engineer": raw name, "status": "free" or "taken by ..."}
        self.add_engineer_lookup = {}

        # sort state for the plan list and right-hand reference panels -
        # default groups modules the same way as the Blueprint dropdown
        # (Core, Optional, Weapons, Utility), alphabetical within each group.
        self.tree_sort_state = {"column": "category", "reverse": False}
        self.ref_sort_state = {"column": "category", "reverse": False}
        # Default: engineers who are the ONLY G5 source for something float
        # to the top - those are the ones most worth deciding about first.
        self.eng_sort_state = {"column": "exclusive", "reverse": False}

        # The one currently-open "who offers this" popup, if any (see
        # show_module_popup/show_engineer_popup/_close_popup).
        self._popup = None

        # Whichever blueprint/engineer is currently "in focus" (via the Add
        # form, or a click in either reference panel) - the matching rows
        # in the OTHER panel get bumped to the top of the list and
        # selected, see highlight_engineers_for_module/
        # highlight_modules_for_engineer.
        self._highlighted_module = None
        self._highlighted_engineer = None

        self._build_widgets()
        self.refresh()

    def _migrate_legacy_wishlist(self):
        """
        One-time move: earlier versions of this app saved wishlist.json
        next to the script itself. If the new per-user location doesn't
        have a plan yet but the old spot does, copy it across so nobody's
        existing plan silently disappears when they update. Best-effort -
        if anything about this fails, we just carry on with an empty plan
        at the new location rather than crashing the app over it.
        """
        if os.path.exists(WISHLIST_PATH) or not os.path.exists(LEGACY_WISHLIST_PATH):
            return
        try:
            shutil.copy2(LEGACY_WISHLIST_PATH, WISHLIST_PATH)
        except OSError:
            pass

    # ---------- display helpers ----------

    def fmt_eng(self, name):
        if not name:
            return name
        return f"{name} (Colonia)" if name in self.colonia_names else name

    def fmt_option(self, eng, status):
        label = "free" if status == "free" else status
        return f"{self.fmt_eng(eng)} — {label}"

    def style_module_dropdown(self):
        """
        Best-effort: colours individual entries in the Blueprint dropdown's
        popup list to match the module reference panel - black if fully
        available, orange if reduced (some but not all engineers used up),
        grey if no engineer offering it is free right now, or pink if the
        module has any Merc Coin-only blueprint (see data/merc_blueprints.json)
        - pink takes priority over the availability colours, since "you need
        a Merc Coin purchase for this" is worth flagging regardless of
        engineer occupancy. ttk.Combobox has no public per-item styling API,
        so this reaches into the private Tk listbox behind the popdown; if
        that ever breaks on some platform or Tk version, we just silently
        skip the colouring rather than crash.
        """
        try:
            popdown = self.module_combo.tk.call("ttk::combobox::PopdownWindow", self.module_combo)
            listbox = f"{popdown}.f.l"
            availability = matching.module_availability(self.wishlist, self.index)
            for idx, value in enumerate(self.module_combo_values):
                if value in self.module_dividers:
                    color = "#444444"
                elif matching.module_has_merc_only(self.merc_index, value):
                    color = "#a61e4d"
                else:
                    info = availability.get(value)
                    if not info:
                        color = "black"
                    elif info["available_grade"] == 0:
                        color = "#a0a0a0"
                    elif info["available_grade"] < info["max_grade"]:
                        color = "#a0522d"
                    else:
                        color = "black"
                self.module_combo.tk.call(listbox, "itemconfigure", idx, "-foreground", color)
        except tk.TclError:
            pass

    def style_recipe_dropdown(self):
        """
        Same best-effort trick as style_module_dropdown, but for the Effect
        dropdown - flags blueprints that are only obtainable on a Merc-Coin-
        purchased module ("merc_only", see data/merc_blueprints.json) with
        pink text, matching INARA's own pink-for-Merc-Coin convention.
        Everything else (including "compatible" tags, which also work on a
        normally-acquired module) stays plain black - only the merc_only
        ones are worth calling out visually.
        """
        try:
            popdown = self.recipe_combo.tk.call("ttk::combobox::PopdownWindow", self.recipe_combo)
            listbox = f"{popdown}.f.l"
            module = self.module_var.get()
            for idx, effect in enumerate(self.recipe_combo["values"]):
                status = matching.merc_status_for(self.merc_index, module, effect)
                fg = "#a61e4d" if status == matching.MERC_ONLY else "black"
                self.recipe_combo.tk.call(listbox, "itemconfigure", idx, "-foreground", fg, "-background", "white")
        except tk.TclError:
            pass

    def _build_module_dropdown_values(self, category_order, module_categories):
        """
        Builds the Blueprint dropdown's values: modules grouped by slot
        type (Core / Optional / Weapons / Utility) in that order, each
        group preceded by a named, non-selectable-looking divider line.
        Returns (values, dividers) where dividers is the set of divider
        strings so the app can recognise and ignore them if picked.
        """
        grouped = matching.grouped_module_list(self.index, category_order, module_categories)
        values = []
        dividers = set()
        for category, modules in grouped:
            divider = f"── {category.upper()} ──"
            dividers.add(divider)
            values.append(divider)
            values.extend(modules)
        return values, dividers

    # ---------- UI construction ----------

    def _build_widgets(self):
        self.main_paned = ttk.Panedwindow(self, orient="horizontal")
        self.main_paned.pack(fill="both", expand=True)

        left = ttk.Frame(self.main_paned)
        right = ttk.Frame(self.main_paned)
        self.main_paned.add(left, weight=3)
        self.main_paned.add(right, weight=1)

        self._build_left(left)
        self._build_right(right)

    def _build_left(self, left):
        top = ttk.Frame(left, padding=10)
        top.pack(fill="x")

        # Two rows instead of one long one, so the Add button never ends up
        # off-screen just because the window (or the right-hand panel) is
        # wide/narrow at a given moment - each row is much shorter on its own.
        ttk.Label(top, text="Blueprint:").grid(row=0, column=0, sticky="w")
        self.module_var = tk.StringVar()
        self.module_combo = ttk.Combobox(
            top, textvariable=self.module_var, values=self.module_combo_values,
            state="readonly", width=28,
        )
        self.module_combo.grid(row=0, column=1, padx=(4, 12), pady=(0, 6))
        self.module_combo.bind("<<ComboboxSelected>>", self.on_module_selected)
        # Deferred via after(): on the very first click ever, Tk hasn't
        # finished building/populating the popdown listbox yet at the
        # moment this fires, so colouring it immediately silently no-ops.
        # Scheduling it a beat later runs it after Tk's own popdown setup
        # for this click, so it colours correctly from the first open too.
        self.module_combo.bind("<Button-1>", lambda e: self.after(1, self.style_module_dropdown))

        ttk.Label(top, text="Effect:").grid(row=0, column=2, sticky="w")
        self.recipe_var = tk.StringVar()
        self.recipe_combo = ttk.Combobox(
            top, textvariable=self.recipe_var, state="readonly", width=18,
        )
        self.recipe_combo.grid(row=0, column=3, padx=(4, 12), pady=(0, 6))
        self.recipe_combo.bind("<Button-1>", lambda e: self.after(1, self.style_recipe_dropdown))
        self.recipe_combo.bind("<<ComboboxSelected>>", self.on_recipe_selected)

        ttk.Label(top, text="Grade:").grid(row=0, column=4, sticky="w")
        self.grade_var = tk.StringVar()
        self.grade_combo = ttk.Combobox(
            top, textvariable=self.grade_var, state="readonly", width=5,
        )
        self.grade_combo.grid(row=0, column=5, padx=(4, 0), pady=(0, 6))
        self.grade_combo.bind("<<ComboboxSelected>>", self.on_grade_selected)

        ttk.Label(top, text="Pin at:").grid(row=1, column=0, sticky="w")
        self.engineer_var = tk.StringVar()
        self.engineer_combo = ttk.Combobox(
            top, textvariable=self.engineer_var, state="readonly", width=30,
        )
        self.engineer_combo.grid(row=1, column=1, columnspan=3, padx=(4, 12), sticky="we")
        self.engineer_combo.bind("<<ComboboxSelected>>", self.on_engineer_selected)

        ttk.Button(top, text="Add to plan", command=self.add_item).grid(row=1, column=4, columnspan=2, sticky="w")

        self.engineer_hint_var = tk.StringVar()
        ttk.Label(
            top, textvariable=self.engineer_hint_var, foreground="#a0522d", wraplength=520, justify="left",
        ).grid(row=2, column=0, columnspan=6, sticky="w", pady=(4, 0))

        bottom_buttons = ttk.Frame(left, padding=(10, 6, 10, 6))
        bottom_buttons.pack(fill="x")
        ttk.Button(bottom_buttons, text="Change engineer...", command=self.change_engineer_selected).pack(side="left")
        ttk.Button(bottom_buttons, text="Toggle Pinned/Planned", command=self.toggle_done).pack(side="left", padx=6)
        ttk.Button(bottom_buttons, text="Remove selected", command=self.remove_selected).pack(side="left")
        ttk.Button(bottom_buttons, text="Clear all", command=self.clear_all).pack(side="left", padx=6)
        ttk.Button(bottom_buttons, text="Export to CSV...", command=self.export_to_csv).pack(side="left", padx=6)
        ttk.Button(bottom_buttons, text="Import from CSV...", command=self.import_from_csv).pack(side="left")
        ttk.Label(
            bottom_buttons,
            text='Tip: double-click "Pinned at" to try a different engineer, "Your notes" to '
                 'edit your note, or anywhere else to toggle Pinned/Planned.',
            foreground="#666666",
        ).pack(side="left", padx=12)

        columns = ("category", "module", "recipe", "grade", "engineer", "state", "issue", "alternatives", "user_note", "note")
        self.tree_headings = {
            "category": "Category",
            "module": "Blueprint",
            "recipe": "Effect",
            "grade": "Grade",
            "engineer": "Pinned at",
            "state": "State",
            "issue": "Issue",
            "alternatives": "Other engineers who offer it",
            "note": "Note",
            "user_note": "Your notes",
        }
        widths = {
            "category": 70, "module": 165, "recipe": 115, "grade": 85, "engineer": 160,
            "state": 70, "issue": 80, "alternatives": 220, "note": 250, "user_note": 180,
        }

        tree_frame = ttk.Frame(left, padding=(10, 0, 10, 0))
        tree_frame.pack(fill="both", expand=True)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=18)
        for col in columns:
            self.tree.column(col, width=widths[col], anchor="w")
        self.update_tree_headings()  # sets header text + click-to-sort commands

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<Double-1>", self.on_tree_double_click)

        self.tree.tag_configure("ok", foreground="black")
        self.tree.tag_configure("pinned", foreground="#0a6e0a")
        self.tree.tag_configure("conflict", foreground="#a0522d", background="#fde2d0")
        self.tree.tag_configure("duplicate", foreground="#a0a0a0", background="#fff2d6")
        self.tree.tag_configure("max_grade", font=("TkDefaultFont", 9, "bold"))

        self.status_label = ttk.Label(left, padding=(10, 8, 10, 10), font=("TkDefaultFont", 10, "bold"))
        self.status_label.pack(fill="x")

    def _build_right(self, right):
        vpaned = ttk.Panedwindow(right, orient="vertical")
        vpaned.pack(fill="both", expand=True)

        module_frame = ttk.Frame(vpaned)
        engineer_frame = ttk.Frame(vpaned)
        vpaned.add(module_frame, weight=1)
        vpaned.add(engineer_frame, weight=1)

        self._build_module_panel(module_frame)
        self._build_engineer_panel(engineer_frame)

    def _build_module_panel(self, container):
        ttk.Label(
            container, text="Module reference", font=("TkDefaultFont", 10, "bold"),
        ).pack(anchor="w", padx=8, pady=(8, 2))
        ttk.Label(
            container,
            text="Every blueprint's best grade anywhere, and what's still "
                 "reachable given engineers already used in your plan.",
            foreground="#666666", wraplength=300, justify="left",
        ).pack(anchor="w", padx=8, pady=(0, 8))

        columns = ("category", "module", "max_grade", "avail_grade", "free")
        self.ref_headings = {
            "category": "Category",
            "module": "Blueprint",
            "max_grade": "Max grade",
            "avail_grade": "Still available",
            "free": "Free engineers",
        }
        widths = {"category": 75, "module": 150, "max_grade": 70, "avail_grade": 95, "free": 85}

        ref_frame = ttk.Frame(container)
        ref_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        ref_frame.columnconfigure(0, weight=1)
        ref_frame.rowconfigure(0, weight=1)

        self.ref_tree = ttk.Treeview(ref_frame, columns=columns, show="headings", height=14)
        for col in columns:
            self.ref_tree.column(col, width=widths[col], anchor="w")
        self.update_ref_headings()  # sets header text + click-to-sort commands

        # Horizontal + vertical scrollbars, since the right panel may be
        # narrower than all the columns want - nothing should be invisibly
        # clipped, just scrollable.
        ref_vsb = ttk.Scrollbar(ref_frame, orient="vertical", command=self.ref_tree.yview)
        ref_hsb = ttk.Scrollbar(ref_frame, orient="horizontal", command=self.ref_tree.xview)
        self.ref_tree.configure(yscrollcommand=ref_vsb.set, xscrollcommand=ref_hsb.set)
        self.ref_tree.grid(row=0, column=0, sticky="nsew")
        ref_vsb.grid(row=0, column=1, sticky="ns")
        ref_hsb.grid(row=1, column=0, sticky="ew")

        self.ref_tree.tag_configure("full", foreground="black")
        self.ref_tree.tag_configure("reduced", foreground="#a0522d")
        self.ref_tree.tag_configure("unavailable", foreground="#a0a0a0")

        self.ref_tree.bind("<Button-1>", self.on_ref_tree_click)

    def _build_engineer_panel(self, container):
        ttk.Label(
            container, text="Engineers", font=("TkDefaultFont", 10, "bold"),
        ).pack(anchor="w", padx=8, pady=(8, 2))
        ttk.Label(
            container,
            text="All 25 ship engineers - greyed out once their one pin "
                 "slot is used by something in your plan.",
            foreground="#666666", wraplength=300, justify="left",
        ).pack(anchor="w", padx=8, pady=(0, 8))

        columns = ("engineer", "status", "exclusive", "used_for")
        self.eng_headings = {
            "engineer": "Engineer",
            "status": "Status",
            "exclusive": "Sole G5 source for",
            "used_for": "Pinned to",
        }
        widths = {"engineer": 135, "status": 50, "exclusive": 150, "used_for": 190}

        eng_frame = ttk.Frame(container)
        eng_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        eng_frame.columnconfigure(0, weight=1)
        eng_frame.rowconfigure(0, weight=1)

        self.eng_tree = ttk.Treeview(eng_frame, columns=columns, show="headings", height=14)
        for col in columns:
            self.eng_tree.column(col, width=widths[col], anchor="w")
        self.update_eng_headings()

        eng_vsb = ttk.Scrollbar(eng_frame, orient="vertical", command=self.eng_tree.yview)
        eng_hsb = ttk.Scrollbar(eng_frame, orient="horizontal", command=self.eng_tree.xview)
        self.eng_tree.configure(yscrollcommand=eng_vsb.set, xscrollcommand=eng_hsb.set)
        self.eng_tree.grid(row=0, column=0, sticky="nsew")
        eng_vsb.grid(row=0, column=1, sticky="ns")
        eng_hsb.grid(row=1, column=0, sticky="ew")

        self.eng_tree.tag_configure("free", foreground="black")
        self.eng_tree.tag_configure("used", foreground="#a0a0a0")
        self.eng_tree.tag_configure("critical", font=("TkDefaultFont", 9, "bold"))

        self.eng_tree.bind("<Button-1>", self.on_eng_tree_click)

    def on_module_selected(self, event=None):
        module = self.module_var.get()

        if module in self.module_dividers:
            # A section header got picked, not an actual blueprint - clear
            # the dependent fields and prompt for a real selection instead
            # of treating the divider text as a module.
            self.grade_combo["values"] = []
            self.grade_var.set("")
            self.recipe_combo["values"] = []
            self.recipe_var.set("")
            self.engineer_combo["values"] = []
            self.engineer_var.set("")
            self.engineer_hint_var.set("That's a section header - pick a blueprint underneath it.")
            self.update_merc_field_colors()
            self.highlight_engineers_for_module(None)
            return

        # Only offer grades still reachable via at least one engineer who
        # isn't already committed to something else in the plan - no point
        # letting you pick a grade that's already fully spoken for.
        availability = matching.module_availability(self.wishlist, self.index)
        avail_g = availability.get(module, {}).get("available_grade", 0)
        grades = [str(g) for g in range(1, avail_g + 1)]
        self.grade_combo["values"] = grades
        self.grade_var.set(grades[-1] if grades else "")

        recipes = matching.recipes_for_module(self.recipes_index, module)
        self.recipe_combo["values"] = recipes
        if recipes:
            self.recipe_var.set(recipes[0])
        self.style_recipe_dropdown()
        self.update_merc_field_colors()
        self.highlight_engineers_for_module(module)

        self.update_engineer_options()

        if module and not grades:
            self.engineer_hint_var.set(
                f"⚠ Every engineer who offers {module} is already used "
                "elsewhere in your plan - free one up to add this."
            )

    def on_grade_selected(self, event=None):
        self.update_engineer_options()

    def on_recipe_selected(self, event=None):
        self.update_merc_field_colors()

    def update_merc_field_colors(self):
        """
        The itemconfigure trick in style_module_dropdown/style_recipe_dropdown
        only colours entries inside the OPEN dropdown list - ttk.Combobox
        shows its currently-selected value using the widget's own
        "foreground" option, which is a separate thing entirely. Without
        this, a merc_only module/effect looks pink while you're browsing
        the list but goes back to plain black the moment you actually pick
        it, which defeats the point. This keeps the closed field itself
        pink too, for whichever module/effect is currently selected.
        """
        module = self.module_var.get()
        recipe = self.recipe_var.get()
        module_color = "#a61e4d" if matching.module_has_merc_only(self.merc_index, module) else "black"
        recipe_color = (
            "#a61e4d" if matching.merc_status_for(self.merc_index, module, recipe) == matching.MERC_ONLY else "black"
        )
        self.module_combo.configure(foreground=module_color)
        self.recipe_combo.configure(foreground=recipe_color)

    def update_engineer_options(self):
        module = self.module_var.get()
        grade_str = self.grade_var.get()
        self.add_engineer_lookup = {}
        if not module or not grade_str:
            self.engineer_combo["values"] = []
            self.engineer_var.set("")
            self.engineer_hint_var.set("")
            return

        grade = int(grade_str)
        options = matching.engineer_options_with_status(self.wishlist, self.index, NEW_ITEM_SENTINEL, module, grade)
        display_values = []
        default_display = None
        for eng, status in options:
            disp = self.fmt_option(eng, status)
            self.add_engineer_lookup[disp] = {"engineer": eng, "status": status}
            display_values.append(disp)
            if status == "free" and default_display is None:
                default_display = disp

        self.engineer_combo["values"] = display_values
        chosen = default_display or (display_values[0] if display_values else "")
        self.engineer_var.set(chosen)
        self.on_engineer_selected()

    def on_engineer_selected(self, event=None):
        disp = self.engineer_var.get()
        info = self.add_engineer_lookup.get(disp)
        if not info or info["status"] == "free":
            self.engineer_hint_var.set("")
        else:
            self.engineer_hint_var.set(
                f"⚠ {self.fmt_eng(info['engineer'])} is already {info['status']}. "
                "You'd need to remove or reassign that item to free them up."
            )
        self.highlight_modules_for_engineer(info["engineer"] if info else None)

    # ---------- actions ----------

    def add_item(self):
        module = self.module_var.get()
        recipe = self.recipe_var.get()
        grade_str = self.grade_var.get()
        disp = self.engineer_var.get()
        info = self.add_engineer_lookup.get(disp)
        if not module or not grade_str or not recipe or not info:
            messagebox.showwarning(
                "Missing selection",
                "Pick a blueprint, effect, grade, and engineer first.",
            )
            return
        grade = int(grade_str)
        engineer = info["engineer"]

        new_key = (module, recipe, grade)
        for item in self.wishlist:
            if matching.item_key(item) == new_key:
                messagebox.showinfo(
                    "Already on the list",
                    f"{module} - {recipe} G{grade} is already in your plan. "
                    "No need to pin the same blueprint twice.",
                )
                return

        if info["status"] != "free":
            proceed = messagebox.askyesno(
                "Engineer already pinned elsewhere",
                f"{self.fmt_eng(engineer)} is already {info['status']}.\n\n"
                "To actually get this pin, you'd need to remove or reassign that item "
                "first. Add this to your plan anyway, shown as a conflict to resolve later?",
            )
            if not proceed:
                return

        self.wishlist.append({
            "module": module, "recipe": recipe, "grade": grade,
            "engineer": engineer, "done": False,
        })
        self._persist()
        self.refresh()

    def on_tree_double_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        col_id = self.tree.identify_column(event.x)  # e.g. "#4"
        col_index = int(col_id.replace("#", "")) - 1
        col_name = self.tree["columns"][col_index]
        idx = int(row_id)
        if col_name == "engineer":
            self.change_engineer_dialog(idx)
        elif col_name == "user_note":
            self.edit_note_dialog(idx)
        else:
            self.toggle_done_index(idx)

    def edit_note_dialog(self, idx):
        """Small modal for typing/editing your own freeform note on a plan
        item - separate from the auto-generated conflict/duplicate Note."""
        item = self.wishlist[idx]
        dialog = tk.Toplevel(self)
        dialog.title("Edit note")
        dialog.transient(self)
        dialog.resizable(False, False)

        label = f"{item['module']} ({matching.item_recipe(item)}) G{item['grade']}"
        ttk.Label(dialog, text=label, font=("TkDefaultFont", 9, "bold"), padding=(10, 10, 10, 0)).pack(anchor="w")

        text = tk.Text(dialog, width=50, height=5, wrap="word")
        text.insert("1.0", item.get("note", ""))
        text.pack(padx=10, pady=10)
        text.focus_set()

        def save():
            self.wishlist[idx]["note"] = text.get("1.0", "end").rstrip("\n")
            self._persist()
            self.refresh()
            dialog.destroy()

        buttons = ttk.Frame(dialog, padding=(10, 0, 10, 10))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Save", command=save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=6)

        dialog.grab_set()
        dialog.wait_window()

    def toggle_done_index(self, idx):
        self.wishlist[idx]["done"] = not self.wishlist[idx].get("done", False)
        self._persist()
        self.refresh()

    def toggle_done(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No row selected", "Select a row first.")
            return
        self.toggle_done_index(int(sel[0]))

    def change_engineer_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No row selected", "Select a row first.")
            return
        self.change_engineer_dialog(int(sel[0]))

    def change_engineer_dialog(self, idx):
        item = self.wishlist[idx]
        module, grade = item["module"], item["grade"]
        recipe = matching.item_recipe(item)
        options = matching.engineer_options_with_status(self.wishlist, self.index, idx, module, grade)
        if not options:
            messagebox.showinfo("No engineers", f"No engineer offers {module} at grade {grade}.")
            return

        lookup = {}
        display_values = []
        current_display = None
        for eng, status in options:
            disp = self.fmt_option(eng, status)
            lookup[disp] = eng
            display_values.append(disp)
            if eng == item.get("engineer"):
                current_display = disp

        dialog = tk.Toplevel(self)
        dialog.title("Change engineer")
        dialog.resizable(False, False)
        dialog.transient(self)

        ttk.Label(
            dialog, text=f"{module} — {recipe} G{grade}",
            font=("TkDefaultFont", 10, "bold"), padding=(12, 12, 12, 0),
        ).pack(anchor="w")
        ttk.Label(
            dialog, text="Choose which engineer to pin this at:",
            padding=(12, 4, 12, 4),
        ).pack(anchor="w")

        combo_var = tk.StringVar(value=current_display or display_values[0])
        combo = ttk.Combobox(dialog, values=display_values, textvariable=combo_var, state="readonly", width=42)
        combo.pack(padx=12, pady=(0, 6))

        hint_var = tk.StringVar()
        ttk.Label(dialog, textvariable=hint_var, foreground="#a0522d", padding=(12, 0, 12, 8), wraplength=380).pack(anchor="w")

        def update_hint(event=None):
            disp = combo_var.get()
            eng, status = next((o for o in options if self.fmt_option(*o) == disp), (None, None))
            if status and status != "free":
                hint_var.set(f"⚠ Already {status}.")
            else:
                hint_var.set("✓ Free.")

        combo.bind("<<ComboboxSelected>>", update_hint)
        update_hint()

        btns = ttk.Frame(dialog, padding=(12, 0, 12, 12))
        btns.pack(fill="x")

        def confirm():
            new_engineer = lookup.get(combo_var.get())
            if new_engineer:
                self.wishlist[idx]["engineer"] = new_engineer
                self._persist()
                self.refresh()
            dialog.destroy()

        ttk.Button(btns, text="Update", command=confirm).pack(side="right")
        ttk.Button(btns, text="Cancel", command=dialog.destroy).pack(side="right", padx=6)

        dialog.grab_set()
        dialog.wait_window()

    def remove_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        del self.wishlist[idx]
        self._persist()
        self.refresh()

    def clear_all(self):
        if not self.wishlist:
            return
        if messagebox.askyesno("Clear all", "Remove everything from your plan?"):
            self.wishlist = []
            self._persist()
            self.refresh()

    def _persist(self):
        matching.save_wishlist(WISHLIST_PATH, self.wishlist)

    def export_to_csv(self):
        """
        Exports exactly what's currently shown in the main plan table - same
        rows, same columns, same sort order - to a CSV file the user picks.
        Doesn't touch the saved plan itself; this is a one-off snapshot.
        """
        if not self.tree.get_children():
            messagebox.showinfo("Nothing to export", "Your plan is empty - add something first.")
            return

        path = filedialog.asksaveasfilename(
            title="Export plan to CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="elite_pins_plan.csv",
        )
        if not path:
            return

        columns = self.tree["columns"]
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([self.tree_headings[c] for c in columns])
                for iid in self.tree.get_children():
                    writer.writerow(self.tree.item(iid, "values"))
        except OSError as e:
            messagebox.showerror("Export failed", f"Could not write CSV file:\n{e}")
            return

        messagebox.showinfo("Export complete", f"Plan exported to:\n{path}")

    def import_from_csv(self):
        """
        Imports rows from a CSV in the same shape Export to CSV produces
        (header row with "Blueprint", "Effect", "Grade", "Pinned at",
        "State", and optionally "Your notes"). Adds valid rows to your
        CURRENT plan (doesn't replace it - clear first yourself if you
        want a clean slate). Any row that doesn't parse cleanly - unknown
        blueprint, unrecognised effect, unparsable grade, an engineer who
        doesn't actually offer that blueprint, or just a malformed line -
        is silently skipped rather than aborting the whole import; you get
        a count of what was imported vs. skipped afterwards.
        """
        path = filedialog.askopenfilename(
            title="Import plan from CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return

        known_engineers = {e["name"] for e in self.engineers}
        imported, skipped = [], 0

        try:
            with open(path, "r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    try:
                        item = self._parse_csv_row(row, known_engineers)
                    except Exception:
                        item = None
                    if item is None:
                        skipped += 1
                    else:
                        imported.append(item)
        except OSError as e:
            messagebox.showerror("Import failed", f"Could not read CSV file:\n{e}")
            return

        if imported:
            self.wishlist.extend(imported)
            self._persist()
            self.refresh()

        messagebox.showinfo(
            "Import complete",
            f"Added {len(imported)} item(s) to your plan.\n"
            f"Skipped {skipped} row(s) that didn't look like a valid pin.",
        )

    def _parse_csv_row(self, row, known_engineers):
        """Returns a wishlist item dict from one CSV row, or None if the
        row is unusable in any way. Never raises - any weirdness just
        means "skip this one"."""
        module = (row.get("Blueprint") or "").strip()
        if module not in self.index:
            return None

        recipe = (row.get("Effect") or "").strip()
        if recipe not in matching.recipes_for_module(self.recipes_index, module):
            return None

        grade_match = re.match(r"G(\d+)", (row.get("Grade") or "").strip())
        if not grade_match:
            return None
        grade = int(grade_match.group(1))
        if grade < 1 or grade > matching.max_grade_for_module(self.index, module):
            return None

        engineer_raw = (row.get("Pinned at") or "").strip()
        engineer = ""
        if engineer_raw and engineer_raw != "-":
            engineer = engineer_raw.replace(" (Colonia)", "").strip()
            if engineer not in known_engineers:
                return None
            if engineer not in matching.eligible_engineers(self.index, module, grade):
                return None

        state = (row.get("State") or "").strip()
        note = row.get("Your notes") or ""

        return {"module": module, "recipe": recipe, "grade": grade, "engineer": engineer, "done": state == "Pinned", "note": note}

    # ---------- rendering ----------

    def sort_tree(self, column):
        if self.tree_sort_state["column"] == column:
            self.tree_sort_state["reverse"] = not self.tree_sort_state["reverse"]
        else:
            self.tree_sort_state = {"column": column, "reverse": False}
        self.refresh()

    def update_tree_headings(self):
        arrow = " ▼" if self.tree_sort_state["reverse"] else " ▲"
        for col, label in self.tree_headings.items():
            text = label + (arrow if col == self.tree_sort_state["column"] else "")
            self.tree.heading(col, text=text, command=lambda c=col: self.sort_tree(c))

    def refresh(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        results = matching.compute_plan(self.wishlist, self.index)
        pinned_count = 0
        planned_ok_count = 0
        dup_count = 0
        conflict_count = 0

        row_records = []
        for i, r in enumerate(results):
            grade_display = f"G{r['grade']}" + (" (MAX)" if r["is_max_grade"] else "")
            others = [self.fmt_eng(e) for e in r["eligible"] if e != r["engineer"]]
            engineer_display = self.fmt_eng(r["engineer"]) or "-"
            category = self.module_categories.get(r["module"], matching.OTHER_CATEGORY)
            tags = []
            issue, note = "", ""

            if r["duplicate"]:
                dup_count += 1
                issue = "Duplicate"
                note = "Same blueprint, effect, and grade already in your plan above."
                tags.append("duplicate")
                state = "-"
            elif r["conflict"]:
                conflict_count += 1
                issue = "Conflict"
                note = (
                    f"To pin this at {engineer_display}, remove or reassign "
                    f"{r['conflict_with']} above — it's already using that engineer."
                )
                tags.append("conflict")
                state = "Pinned" if r["done"] else "Planned"
            else:
                state = "Pinned" if r["done"] else "Planned"
                if r["done"]:
                    pinned_count += 1
                    tags.append("pinned")
                else:
                    planned_ok_count += 1
                    tags.append("ok")

            if r["is_max_grade"] and not r["duplicate"]:
                tags.append("max_grade")

            row_records.append({
                "iid": str(i),
                "category": category,
                "category_rank": self.category_rank.get(category, len(self.category_order)),
                "module": r["module"],
                "recipe": r["recipe"],
                "grade": r["grade"],
                "grade_display": grade_display,
                "engineer_display": engineer_display,
                "state": state,
                "issue": issue,
                "alternatives": ", ".join(others) or "-",
                "note": note,
                "user_note": self.wishlist[i].get("note", ""),
                "tags": tuple(tags),
            })

        # Stable pre-sort alphabetically by blueprint so ties within any
        # chosen column (especially "category") come out consistently.
        row_records.sort(key=lambda row: row["module"].lower())

        tree_sort_keys = {
            "category": lambda row: row["category_rank"],
            "module": lambda row: row["module"].lower(),
            "recipe": lambda row: row["recipe"].lower(),
            "grade": lambda row: row["grade"],
            "engineer": lambda row: row["engineer_display"].lower(),
            "state": lambda row: row["state"],
            "issue": lambda row: row["issue"],
            "user_note": lambda row: row["user_note"].lower(),
        }
        tree_column = self.tree_sort_state["column"]
        row_records.sort(
            key=tree_sort_keys.get(tree_column, tree_sort_keys["category"]),
            reverse=self.tree_sort_state["reverse"],
        )

        for row in row_records:
            self.tree.insert(
                "", "end", iid=row["iid"],
                values=(
                    row["category"], row["module"], row["recipe"], row["grade_display"],
                    row["engineer_display"], row["state"], row["issue"], row["alternatives"],
                    row["user_note"], row["note"],
                ),
                tags=row["tags"],
            )

        self.update_tree_headings()

        total = len(results)
        if total == 0:
            self.status_label.config(text="Add a blueprint above to start planning your pins.")
        else:
            msg = f"{pinned_count} pinned, {planned_ok_count} planned OK, of {total} on your list."
            extras = []
            if conflict_count:
                extras.append(f"{conflict_count} conflict{'s' if conflict_count != 1 else ''}")
            if dup_count:
                extras.append(f"{dup_count} duplicate{'s' if dup_count != 1 else ''}")
            if extras:
                msg += "  (" + ", ".join(extras) + " highlighted below.)"
            self.status_label.config(text=msg)

        self.refresh_module_panel()
        self.refresh_engineer_panel()
        self.style_module_dropdown()
        self.style_recipe_dropdown()

        # Occupancy may have just changed - re-sync the Add form's grade and
        # engineer dropdowns for whichever module is currently selected.
        if self.module_var.get():
            self.on_module_selected()

    def sort_ref_tree(self, column):
        if self.ref_sort_state["column"] == column:
            self.ref_sort_state["reverse"] = not self.ref_sort_state["reverse"]
        else:
            self.ref_sort_state = {"column": column, "reverse": False}
        self.refresh_module_panel()

    def update_ref_headings(self):
        arrow = " ▼" if self.ref_sort_state["reverse"] else " ▲"
        for col, label in self.ref_headings.items():
            text = label + (arrow if col == self.ref_sort_state["column"] else "")
            self.ref_tree.heading(col, text=text, command=lambda c=col: self.sort_ref_tree(c))

    # ---- click-for-popup on the two right-hand reference panels ----

    def on_ref_tree_click(self, event):
        row_id = self.ref_tree.identify_row(event.y)
        if not row_id:
            return
        self.highlight_engineers_for_module(row_id)
        self.show_module_popup(event, row_id)

    def on_eng_tree_click(self, event):
        row_id = self.eng_tree.identify_row(event.y)
        if not row_id:
            return
        self.highlight_modules_for_engineer(row_id)
        self.show_engineer_popup(event, row_id)

    def highlight_engineers_for_module(self, module):
        """
        Bumps every engineer who offers `module` to the top of the
        Engineers panel and selects (highlights) them - so picking a
        blueprint (in the Add form, or by clicking it in the Module
        reference panel) shows at a glance, right at the top, who can take
        the pin. Pass None to clear and go back to the normal sort.
        """
        self._highlighted_module = module
        self.refresh_engineer_panel()

    def highlight_modules_for_engineer(self, engineer_name):
        """Same idea in reverse: bumps every blueprint `engineer_name`
        offers to the top of the Module reference panel and selects them."""
        self._highlighted_engineer = engineer_name
        self.refresh_module_panel()

    def show_module_popup(self, event, module):
        entries = self.index.get(module, [])
        _, engineer_owner = matching.compute_ownership(self.wishlist, self.index)

        rows = []
        for entry in entries:
            name = entry["engineer"]
            owner_idx = engineer_owner.get(name)
            if owner_idx is None:
                status = "Free"
            else:
                holder = self.wishlist[owner_idx]
                status = f"Pinned: {holder['module']} ({matching.item_recipe(holder)}) G{holder['grade']}"
                if holder.get("done"):
                    status += " [Pinned]"
            rows.append((self.fmt_eng(name), f"G{entry['max_grade']}", status, name, entry["max_grade"]))

        rows.sort(key=lambda r: (-r[4], r[3].lower()))
        rows = [r[:3] for r in rows]

        availability = matching.module_availability(self.wishlist, self.index).get(module, {})
        free_n = availability.get("free_engineers", 0)
        total_n = availability.get("total_engineers", len(entries))
        subtitle = f"{free_n}/{total_n} engineer(s) still free for this blueprint"

        self._show_popup(
            event,
            title=module,
            subtitle=subtitle,
            columns=("engineer", "max_grade", "status"),
            headings={"engineer": "Engineer", "max_grade": "Max grade", "status": "Status"},
            widths={"engineer": 150, "max_grade": 65, "status": 230},
            rows=rows,
        )

    def show_engineer_popup(self, event, engineer_name):
        eng = next((e for e in self.engineers if e["name"] == engineer_name), None)
        if eng is None:
            return

        _, engineer_owner = matching.compute_ownership(self.wishlist, self.index)
        owner_idx = engineer_owner.get(engineer_name)
        if owner_idx is None:
            subtitle = "Currently free - no pin used here yet."
        else:
            holder = self.wishlist[owner_idx]
            subtitle = f"Currently pinned to: {holder['module']} ({matching.item_recipe(holder)}) G{holder['grade']}"
            if holder.get("done"):
                subtitle += " [Pinned]"

        pinned_module = self.wishlist[owner_idx]["module"] if owner_idx is not None else None

        rows = []
        for bp in sorted(eng.get("blueprints", []), key=lambda b: b["module"].lower()):
            note = "← pinned here" if bp["module"] == pinned_module else ""
            rows.append((bp["module"], f"G{bp['max_grade']}", note))

        self._show_popup(
            event,
            title=self.fmt_eng(engineer_name),
            subtitle=subtitle,
            columns=("module", "max_grade", "note"),
            headings={"module": "Blueprint", "max_grade": "Max grade", "note": ""},
            widths={"module": 190, "max_grade": 65, "note": 100},
            rows=rows,
        )

    def _show_popup(self, event, title, subtitle, columns, headings, widths, rows):
        self._close_popup()

        popup = tk.Toplevel(self)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        self._popup = popup

        card = ttk.Frame(popup, relief="solid", borderwidth=1, padding=8)
        card.pack(fill="both", expand=True)

        ttk.Label(card, text=title, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        ttk.Label(
            card, text=subtitle, foreground="#666666", wraplength=320, justify="left",
        ).pack(anchor="w", pady=(0, 6))

        tree = ttk.Treeview(card, columns=columns, show="headings", height=min(10, max(1, len(rows))))
        for col in columns:
            tree.heading(col, text=headings.get(col, col))
            tree.column(col, width=widths.get(col, 100), anchor="w")
        for row in rows:
            tree.insert("", "end", values=row)
        tree.pack(fill="both", expand=True)

        ttk.Button(card, text="Close", command=self._close_popup).pack(anchor="e", pady=(6, 0))

        popup.update_idletasks()
        width = popup.winfo_reqwidth()
        height = popup.winfo_reqheight()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = min(event.x_root + 12, max(0, screen_w - width - 8))
        y = min(event.y_root + 12, max(0, screen_h - height - 8))
        popup.geometry(f"{width}x{height}+{x}+{y}")

        popup.focus_force()
        popup.bind("<Escape>", lambda e: self._close_popup())
        popup.bind("<FocusOut>", self._on_popup_focus_out)

    def _on_popup_focus_out(self, event):
        # Tk fires FocusOut when focus moves to a child widget inside the
        # same popup (e.g. the Close button) too - only actually close once
        # focus has left the popup toplevel entirely.
        if self._popup is None:
            return
        self.after(50, self._close_popup_if_unfocused)

    def _close_popup_if_unfocused(self):
        if self._popup is None:
            return
        try:
            focused = self._popup.focus_get()
        except (tk.TclError, KeyError):
            focused = None
        if focused is None:
            self._close_popup()

    def _close_popup(self):
        if self._popup is not None:
            try:
                self._popup.destroy()
            except tk.TclError:
                pass
            self._popup = None

    def refresh_module_panel(self):
        for row in self.ref_tree.get_children():
            self.ref_tree.delete(row)

        availability = matching.module_availability(self.wishlist, self.index)
        rows = []
        for module in self.modules:
            category = self.module_categories.get(module, matching.OTHER_CATEGORY)
            rows.append({
                "module": module,
                "category": category,
                "category_rank": self.category_rank.get(category, len(self.category_order)),
                **availability[module],
            })

        # Stable pre-sort alphabetically so ties within any chosen column
        # (especially "category", where many modules share a rank) come
        # out in a sensible, consistent order.
        rows.sort(key=lambda r: r["module"].lower())

        sort_keys = {
            "category": lambda r: r["category_rank"],
            "module": lambda r: r["module"].lower(),
            "max_grade": lambda r: r["max_grade"],
            "avail_grade": lambda r: r["available_grade"],
            "free": lambda r: r["free_engineers"],
        }
        column = self.ref_sort_state["column"]
        rows.sort(key=sort_keys.get(column, sort_keys["category"]), reverse=self.ref_sort_state["reverse"])

        # Whichever engineer is currently "in focus" (see
        # highlight_modules_for_engineer) has their blueprints bumped to
        # the very top, ahead of whatever column sort is active - a stable
        # sort here just moves matches to the front without disturbing
        # their relative order (or anyone else's).
        highlighted_modules = set()
        if self._highlighted_engineer:
            eng = next((e for e in self.engineers if e["name"] == self._highlighted_engineer), None)
            if eng:
                highlighted_modules = {bp["module"] for bp in eng.get("blueprints", [])}
        if highlighted_modules:
            rows.sort(key=lambda r: 0 if r["module"] in highlighted_modules else 1)

        for row in rows:
            max_g, avail_g = row["max_grade"], row["available_grade"]
            free_n, total_n = row["free_engineers"], row["total_engineers"]

            if avail_g == 0:
                tag, avail_display = "unavailable", "None"
            elif avail_g < max_g:
                tag, avail_display = "reduced", f"G{avail_g}"
            else:
                tag, avail_display = "full", f"G{avail_g}"

            self.ref_tree.insert(
                "", "end",
                iid=row["module"],
                values=(row["category"], row["module"], f"G{max_g}", avail_display, f"{free_n}/{total_n}"),
                tags=(tag,),
            )

        self.update_ref_headings()

        if highlighted_modules:
            iids = [m for m in highlighted_modules if self.ref_tree.exists(m)]
            self.ref_tree.selection_set(iids)
            if iids:
                self.ref_tree.see(iids[0])

    def sort_eng_tree(self, column):
        if self.eng_sort_state["column"] == column:
            self.eng_sort_state["reverse"] = not self.eng_sort_state["reverse"]
        else:
            self.eng_sort_state = {"column": column, "reverse": False}
        self.refresh_engineer_panel()

    def update_eng_headings(self):
        arrow = " ▼" if self.eng_sort_state["reverse"] else " ▲"
        for col, label in self.eng_headings.items():
            text = label + (arrow if col == self.eng_sort_state["column"] else "")
            self.eng_tree.heading(col, text=text, command=lambda c=col: self.sort_eng_tree(c))

    def refresh_engineer_panel(self):
        for row in self.eng_tree.get_children():
            self.eng_tree.delete(row)

        _, engineer_owner = matching.compute_ownership(self.wishlist, self.index)

        rows = []
        for eng in self.engineers:
            name = eng["name"]
            owner_idx = engineer_owner.get(name)
            if owner_idx is None:
                used, used_for = False, ""
            else:
                holder = self.wishlist[owner_idx]
                used = True
                used_for = f"{holder['module']} ({matching.item_recipe(holder)}) G{holder['grade']}"
                if holder.get("done"):
                    used_for += " [Pinned]"
            exclusive_modules = self.sole_g5.get(name, [])
            rows.append({
                "name": name,
                "display": self.fmt_eng(name),
                "sort_name": name.lower(),
                "used": used,
                "used_for": used_for,
                "is_exclusive": bool(exclusive_modules),
                "exclusive_display": ", ".join(exclusive_modules) if exclusive_modules else "-",
            })

        # Stable pre-sort alphabetically so ties within any chosen column
        # come out in a sensible, consistent order.
        rows.sort(key=lambda r: r["sort_name"])

        sort_keys = {
            "engineer": lambda r: r["sort_name"],
            "status": lambda r: r["used"],
            "exclusive": lambda r: 0 if r["is_exclusive"] else 1,
            "used_for": lambda r: r["used_for"].lower(),
        }
        column = self.eng_sort_state["column"]
        rows.sort(key=sort_keys.get(column, sort_keys["engineer"]), reverse=self.eng_sort_state["reverse"])

        # Whichever blueprint is currently "in focus" (see
        # highlight_engineers_for_module) has its engineers bumped to the
        # very top, ahead of whatever column sort is active - a stable
        # sort here just moves matches to the front without disturbing
        # their relative order (or anyone else's).
        highlighted_engineers = set()
        if self._highlighted_module:
            highlighted_engineers = {e["engineer"] for e in self.index.get(self._highlighted_module, [])}
        if highlighted_engineers:
            rows.sort(key=lambda r: 0 if r["name"] in highlighted_engineers else 1)

        for row in rows:
            status = "Used" if row["used"] else "Free"
            tags = ["used" if row["used"] else "free"]
            if row["is_exclusive"]:
                tags.append("critical")
            self.eng_tree.insert(
                "", "end",
                iid=row["name"],
                values=(row["display"], status, row["exclusive_display"], row["used_for"] or "-"),
                tags=tuple(tags),
            )

        self.update_eng_headings()

        if highlighted_engineers:
            iids = [n for n in highlighted_engineers if self.eng_tree.exists(n)]
            self.eng_tree.selection_set(iids)
            if iids:
                self.eng_tree.see(iids[0])


if __name__ == "__main__":
    PlannerApp().mainloop()
