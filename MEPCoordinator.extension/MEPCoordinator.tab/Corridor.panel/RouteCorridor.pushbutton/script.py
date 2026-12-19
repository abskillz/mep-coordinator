# -*- coding: utf-8 -*-
"""Route corridor services from a typical section (prototype).

1. Pick the corridor centreline model lines, FIRST the line at the plant/riser end.
2. Choose the typical section CSV, the corridor width and the level.
3. The tool places ducts, pipes, trays and conduits along the path, joins them
   with elbows at the corner, and cuts a check section on the first straight.
"""
from __future__ import print_function

from pyrevit import DB, forms, revit, script

from mepcoord import geometry, layout, section

doc = revit.doc
output = script.get_output()
cfg = script.get_config()


def stop(message):
    forms.alert(message, exitscript=True)


def print_issues(title, issues):
    if not issues:
        return
    output.print_md("### " + title)
    for i in issues:
        mark = ":cross_mark:" if i.level == "error" else ":warning:"
        print(u"{0} {1}".format(mark, i.message))


def main():
    from mepcoord import revit_build  # Revit API imports only once we are running

    # 1. corridor path
    with forms.WarningBar(title="Pick the corridor centreline lines. Start with the line at the "
                                "plant/riser end, then press Finish."):
        picked = revit.pick_elements(message="Pick corridor centreline lines")
    lines = [e for e in (picked or []) if isinstance(e, DB.CurveElement)]
    if not lines:
        script.exit()
    try:
        segs = revit_build.corridor_segments_mm(lines)
        path = geometry.simplify(geometry.chain_segments(segs, start_index=0))
    except ValueError as ex:
        stop(str(ex))

    turns = geometry.turn_angles(path)
    choice = forms.CommandSwitchWindow.show(
        ["Route", "Route, flip direction"],
        message="{0} straight(s), {1} corner(s). The reference wall is on the LEFT "
                "walking from the first line you picked.".format(len(path) - 1, len(turns)))
    if not choice:
        script.exit()
    if choice.endswith("flip direction"):
        path = list(reversed(path))

    # 2. typical section + corridor width + level
    csv_path = forms.pick_file(file_ext="csv", init_dir=cfg.get_option("last_dir", ""),
                               title="Typical corridor section (CSV)")
    if not csv_path:
        script.exit()
    cfg.last_dir = csv_path.rsplit("\\", 1)[0]

    width_txt = forms.ask_for_string(default=cfg.get_option("width", "2400"),
                                     prompt="Corridor clear width, wall to wall (mm)",
                                     title="Corridor width")
    if not width_txt:
        script.exit()
    try:
        width = float(width_txt)
    except ValueError:
        stop("Width must be a number in mm.")
    cfg.width = width_txt
    script.save_config()

    level = getattr(revit.active_view, "GenLevel", None)
    if level is None:
        level = forms.select_levels(multiple=False, title="Level the elevations are measured from")
        if level is None:
            script.exit()

    try:
        services = section.load_csv(csv_path)
    except (section.SectionError, IOError) as ex:
        stop("Could not read the section file:\n{0}".format(ex))

    # 3. checks before touching the model
    sec_issues = section.validate(services, width)
    runs, run_issues = layout.build_runs(path, width, services)
    print_issues("Typical section", sec_issues)
    print_issues("Routing", run_issues)
    if any(i.level == "error" for i in sec_issues + run_issues):
        stop("Nothing was placed. Fix the errors listed in the output window and run again.")
    if sec_issues or run_issues:
        if not forms.alert("There are warnings (see the output window). Place the services anyway?",
                           yes=True, no=True):
            script.exit()

    try:
        types, type_warnings = revit_build.resolve_types(doc, services)
    except ValueError as ex:
        stop(str(ex))
    for w in type_warnings:
        print(u":warning: " + w)

    previous = revit_build.find_previous(doc)
    remove = False
    if previous:
        remove = forms.alert("{0} elements from an earlier run were found. Delete them first?".format(
            len(previous)), yes=True, no=True)

    # 4. build
    top = max(s.box()[3] for s in services)
    with revit.Transaction("MEPCoord: route corridor"):
        if remove:
            revit_build.delete_ids(doc, previous)
        report = revit_build.build_runs(doc, runs, level, types)
        view = None
        try:
            view = revit_build.create_check_section(doc, path, level, width, top, "MEPCoord A-A")
        except Exception as ex:
            report.failures.append(("section", str(ex)))

    # 5. report
    output.print_md("## Corridor routed")
    output.print_table(
        [[r.service.id, r.service.name, r.service.size_label(), len(r.points) - 1] for r in runs],
        columns=["ID", "Service", "Size", "Segments"])
    print("{0} segments and {1} elbows placed on level '{2}'.".format(
        report.segments, report.elbows, level.Name))
    if report.failures:
        output.print_md("### Needs attention")
        for sid, msg in report.failures:
            print(u":warning: {0}: {1}".format(sid, msg))
    if view is not None:
        print("Check section: {0}".format(output.linkify(view.Id, view.Name)))


main()
