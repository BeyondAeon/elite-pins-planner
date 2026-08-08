# Elite Dangerous - Engineer Pin Planner

Plans (and tracks) which blueprint to pin at which of the 25 ship
engineers.

## The rule this app enforces

In-game, you can pin exactly **one blueprint per engineer**, then craft it
remotely at the Remote Workbench up to whatever grade that engineer can
reach for it. So if two blueprints you want are only ever offered by the
same engineer, you can only pin one of them there - the other becomes
impossible unless you free up that slot.

## Running it

Requires Python 3 with Tkinter (included by default in the standard
python.org installer on Windows - no `pip install` needed).

```
python app.py
```

## Building a standalone Windows .exe

If you want an `ElitePinsPlanner.exe` that runs without a Python install
(e.g. to hand to someone else, or just double-click yourself), run:

```
build.bat
```

This installs [PyInstaller](https://pyinstaller.org/) if it isn't already
present, then packages `app.py` and the `data/*.json` files into a single
`dist\ElitePinsPlanner.exe`. You don't need this just to use the app -
`python app.py` is all that's required day-to-day; this is only for
producing a shareable/standalone build. The `.exe` still saves your plan
to `%LOCALAPPDATA%\elitepins\wishlist.json` no matter where you run or
move it from.

PyInstaller's `build/` and `dist/` output folders and the generated
`.spec` file are excluded from version control (see `.gitignore`) - they're
generated build output, not source. `build.bat` itself is tracked, since
it's the build tooling/instructions.

### Automatic builds via GitHub Actions

`.github/workflows/build-exe.yml` builds the same `.exe` on a real Windows
runner in CI, so you don't need a Windows machine at all:

- Push a version tag (e.g. `git tag v1.0.0 && git push origin v1.0.0`) and
  it builds the exe and attaches it to a new GitHub Release automatically.
- Or trigger it manually from the repo's **Actions** tab ("Run workflow")
  to just get a downloadable build artifact without cutting a release.

## Where your plan is saved

Your plan is saved as `wishlist.json` in a per-user data folder, kept
separate from the app's own source files:

- **Linux/Mac:** `~/.elitepins/wishlist.json`
- **Windows:** `%LOCALAPPDATA%\elitepins\wishlist.json` (usually
  `C:\Users\<you>\AppData\Local\elitepins\wishlist.json`)

This means reinstalling, moving, or re-cloning the app itself won't touch
your saved plan, and it's why `wishlist.json` isn't part of this repo
(see `.gitignore`) - it's your data, not the app's source code.

If you had an older copy of this app that saved `wishlist.json` next to
`app.py`, the very first run of this version will automatically copy it
into the new location for you (one-time, best-effort - if it fails for
any reason you just start with an empty plan rather than the app crashing).

## How to use it

1. Pick a **blueprint** (module), an **effect** (the named recipe, e.g.
   Thrusters -> Dirty/Clean/Reinforced), and a **grade**.
2. The **Pin at** dropdown then only lists engineers who actually offer
   that blueprint at that grade, each one labelled `free` or
   `taken by ...` so you can see occupancy before you even add it. If
   you pick one that's already taken, you'll be told exactly what's
   holding it and asked to confirm before it's added (as a `Conflict`
   you can resolve later).
3. Click **Add to plan**. The table shows, for every item:
   - **Grade** - shows `(MAX)` when that's the highest grade obtainable
     for that blueprint from any engineer.
   - **State** - `Planned` (you want it) or `Pinned` (you've actually
     done it in-game). Double-click anywhere on a row *except* the
     "Pinned at" cell, or select it and click **Toggle Pinned/Planned**,
     to flip it as you make progress.
   - **Issue** - blank normally. `Conflict` if the engineer you picked
     is already claimed by another row. `Duplicate` if you've added the
     exact same blueprint+effect+grade twice. Both are highlighted.
   - **Other engineers who offer it** - always shown, even for
     conflicting/duplicate rows, so you can see alternatives.
   - **Note** - explains the conflict/duplicate, and what to remove or
     reassign to actually get this pin.
4. **Changing your mind / optimising**: double-click a row's **Pinned
   at** cell (or select it and click **Change engineer...**) to open a
   picker showing every eligible engineer for that blueprint, each
   marked `free` or `taken by <what>`. Swap engineers around to try and
   resolve conflicts without deleting and re-adding anything.
5. Colonia's four engineers (Mel Brandon, Marsha Hicks, Etienne Dorn,
   Petra Olmanova) are always shown with a `(Colonia)` tag, since they're
   much more of a commitment to reach/change than the rest.
6. An item marked **Pinned** always wins a conflict - if a merely
   Planned item clashes with something you've actually pinned, it's the
   Planned one that gets flagged.
7. Your plan is saved automatically (see "Where your plan is saved" above).
8. **Export to CSV...** saves exactly what's currently shown in the plan
   table (same rows, same sort order) to a CSV file you choose - handy for
   sharing your plan or opening it in a spreadsheet. This is a one-off
   snapshot; it doesn't change or replace your saved plan.
9. **Import from CSV...** reads a CSV in that same shape back in and adds
   the rows to your CURRENT plan (it doesn't replace it - use Clear all
   first if you want a blank slate). Any row that doesn't check out -
   unrecognised blueprint or effect, an unparsable grade, an engineer who
   doesn't actually offer that blueprint at that grade, or just a
   malformed line - is silently skipped rather than stopping the whole
   import; you get a count of what was imported vs. skipped when it's
   done.
10. **Your notes** - double-click that cell on any row to type your own
    freeform note on it (kept separate from the auto-generated Note
    column, which explains conflicts/duplicates). Saved and exported like
    everything else.

## Everything groups by slot type (Core / Optional / Weapons / Utility)

Your plan list, the module reference panel, and the Blueprint dropdown
all default to grouping by the same Elite Dangerous slot categories, in
the same order: **Core**, **Optional**, **Weapons**, **Utility**
(alphabetical by blueprint within each group). Click any column header
in the plan list or module reference to sort by something else instead
- click "Category" again to go back to grouped view.

## Right-hand module reference panel

Alongside your plan is a live list of **every** blueprint (not just the
ones on your list), showing:

- **Max grade** - the best grade obtainable anywhere, a fixed fact about
  the game, unaffected by your plan.
- **Still available** - the best grade you could still get *right now*,
  using only engineers not already committed elsewhere in your plan.
  Shows `None` and greys out once every engineer who offers that
  blueprint is already pinned to something else - a heads-up before you
  even try to add it.
- **Free engineers** - how many of the engineers who offer it are still
  unclaimed, out of how many exist in total.

Rows in orange mean you can still get it, just not at the best possible
grade any more (some capacity already used). It updates automatically
every time you add, remove, reassign, or toggle anything.

Click any column header (Blueprint, Max grade, Still available, Free
engineers) to sort by it - click again to reverse the order. An arrow
(▲/▼) on the header shows the current sort.

## Right-hand engineers panel

Below the module reference is a list of all 25 ship engineers:

- **Status** - `Free` or `Used` (greyed out) depending on whether
  their one pin slot is already claimed by something in your plan.
- **Sole G5 source for** - blueprints where this is the *only* engineer
  who reaches grade 5 at all - if you don't pin it here, you can never
  get that blueprint to G5 anywhere else. These rows are bolded and
  sorted to the top by default (Mel Brandon, Marsha Hicks, Etienne Dorn,
  Petra Olmanova, and Juri Ishmaak all have at least one).
- **Pinned to** - what they're holding, if used (shows `[Pinned]` if
  that item is actually done in-game, not just planned).

Also sortable by clicking the column headers, and updates automatically
alongside everything else.

## Click a row for details

Click any row in the **module reference** panel to get a temporary popup
listing every engineer who offers that blueprint, their max grade, and
whether they're free or already pinned to something. Click any row in the
**engineers** panel to get a popup listing every blueprint that engineer
offers, with a note on whichever one they're currently pinned to. Press
Escape, click Close, or click elsewhere to dismiss the popup.

Alongside the popup, picking a blueprint (whether from the **Blueprint**
dropdown in the Add form, or by clicking its row in the module reference
panel) bumps every engineer who offers it to the top of the **Engineers**
panel and highlights them. Picking an engineer does the same in reverse,
bumping every blueprint they offer to the top of the **Module reference**
panel - whether that's by clicking their row in the Engineers panel, or
by picking them in the **Pin at** dropdown in the Add form (handy for
seeing what else that engineer could do before you commit their slot).

## Blueprint dropdown is grouped by slot type

The Blueprint dropdown is organised into Elite Dangerous's own outfitting
slot types, in this order: **Core**, **Optional**, **Weapons**, **Utility**
(e.g. Frame Shift Drive is Core; Shield Generator is Optional; Beam Laser
is Weapons; Chaff Launcher is Utility). Each group is preceded by a named
divider line like `── WEAPONS ──` so you can see where one group ends and
the next begins while scrolling - the dividers aren't selectable blueprints
themselves; picking one just clears the form and asks you to pick a real
entry underneath it.

## Layout at smaller window sizes

The Add form is two rows (Blueprint/Effect/Grade, then Pin at/Add button)
rather than one long row, and the app biases the initial split so the left
side (Add form + plan list) always gets priority width over the reference
panels - so the Add button won't disappear just because the window is
narrow or the right-hand panel wants more room. All three tables (plan
list, module reference, engineers) now have both vertical and horizontal
scrollbars, so if a table is ever narrower than its columns want, you can
scroll to see everything rather than it being invisibly clipped. You can
still drag the divider between the two halves to resize them.

## Dropdown entries are greyed out when unavailable

Inside the Blueprint dropdown itself, each entry is colour-coded the same
way as the module reference panel: black if fully available, orange if
reduced (some engineers used up, but not all), grey if every engineer who
offers it is already committed elsewhere in your plan. This uses a
best-effort reach into Tk's internals (`ttk.Combobox` has no public
per-item styling API) - if your Tk/theme doesn't support it, the colours
just won't show, but the actual behaviour (grade list going empty with an
explanation) still works regardless.

## Add form now reflects live availability

The **Grade** dropdown only lists grades still reachable via at least
one engineer who isn't already committed elsewhere in your plan - if
every engineer offering a blueprint is used up, that blueprint's grade
list goes empty and you're told why. The Grade/Effect/Engineer options
re-sync automatically every time your plan changes (add, remove,
reassign, toggle), so switching back to a module you were just working
on always shows current availability.

## Merc Coin blueprints (Operations update, 2026-07-01)

Elite Dangerous's Operations update added a new currency, Merc Coin, earned
from Operations missions. It buys certain modules as a one-time purchase
(separate from the pin system - this app doesn't track that purchase step
at all), and some of those modules can then be engineered like normal, just
with a subset of blueprints - some shared with the ordinary version of the
module, some exclusive to the Merc-Coin-purchased one.

`data/merc_blueprints.json` tags individual (module, effect) pairs as
`"compatible"` (also craftable on a normal module) or `"merc_only"`
(Merc-Coin-purchased modules only). It ships empty/sparse on purpose - this
content is brand new and not yet fully catalogued anywhere, so it's meant
to be filled in as you confirm specifics in-game rather than guessed at.
Only "merc_only" shows up colour-coded - pink text, matching INARA's own
pink-for-Merc-Coin convention - in both the **Blueprint** dropdown (the
module itself, e.g. Cargo Rack) and the **Effect** dropdown (the specific
blueprint, e.g. Extended). "compatible" is tracked in the data but isn't
visually called out, since it also works on a normal module and isn't the
thing you need to watch out for.

## Files

- `app.py` - Tkinter GUI, the thing you run.
- `matching.py` - the planning/conflict logic (pure Python, no GUI deps,
  has its own tests), plus the per-user data directory logic.
- `data/engineers.json` - all 25 ship engineers with their blueprints,
  max grades, locations, unlock requirements, and a `colonia` flag
  (sourced from INARA).
- `data/blueprints.json` - named blueprint effects per module (e.g.
  Thrusters -> Clean/Dirty/Reinforced), used to tell variants apart and
  catch true duplicates (sourced from INARA).
- `data/module_categories.json` - which outfitting slot type (Core /
  Optional / Weapons / Utility) each module belongs to, used to group the
  Blueprint dropdown and the reference panels.
- `data/merc_blueprints.json` - Merc Coin compatible/exclusive tags for
  individual blueprints (see "Merc Coin blueprints" above). Sparse/empty
  by default - edit it in as you confirm things in-game.
- `test_matching.py` - run with `python test_matching.py` to sanity-check
  the logic.
- `build.bat` - packages the app into a standalone `ElitePinsPlanner.exe`
  via PyInstaller (see "Building a standalone Windows .exe" above).

## Notes / limitations

- Which engineers are selectable for a blueprint is worked out from
  module + grade (that's what actually determines eligibility in-game -
  any engineer who can reach that module's grade can pin any named
  effect there). The **effect** field is for your own bookkeeping and
  duplicate detection - it doesn't change who's eligible.
- Cargo Rack, Module Reinforcement Package, Mining Laser, Abrasion
  Blaster, and Enzyme Missile Rack used to have no distinct named
  blueprint variants at all (just "Standard"). The 2026-07-01 Operations
  update gave each of them exactly one real named effect (Extended,
  Heavy duty, Long range, Far-reaching, High-yield) - see "Merc Coin
  blueprints" above, since at least the first two are Merc Coin only.
- If you have an older `wishlist.json` from before the "Pin at",
  "Pinned/Planned", or effect features existed, it'll still load fine -
  missing fields just default sensibly (no engineer, "Planned", "Standard").
