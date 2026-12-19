# -*- coding: utf-8 -*-
"""Everything that touches the Revit API: types, element creation, elbows, sections.

Coordinates coming in from layout are millimetres relative to the level;
Revit works in feet, so convert at this boundary only.
"""
from __future__ import division

from Autodesk.Revit.DB import (
    BoundingBoxXYZ, BuiltInCategory, BuiltInParameter, ConnectorProfileType,
    Element, ElementId, ElementMulticategoryFilter, FilteredElementCollector,
    Transform, ViewFamily, ViewFamilyType, ViewSection, XYZ,
)
from Autodesk.Revit.DB.Electrical import CableTray, CableTrayType, Conduit, ConduitType
from Autodesk.Revit.DB.Mechanical import Duct, DuctType, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType, PipingSystemType
from System.Collections.Generic import List

MM_PER_FT = 304.8
TAG_PREFIX = "MEPCoord|"

TAGGED_CATEGORIES = [
    BuiltInCategory.OST_DuctCurves, BuiltInCategory.OST_DuctFitting,
    BuiltInCategory.OST_PipeCurves, BuiltInCategory.OST_PipeFitting,
    BuiltInCategory.OST_CableTray, BuiltInCategory.OST_CableTrayFitting,
    BuiltInCategory.OST_Conduit, BuiltInCategory.OST_ConduitFitting,
]


def mm2ft(v):
    return v / MM_PER_FT


def ft2mm(v):
    return v * MM_PER_FT


def element_name(e):
    try:
        return Element.Name.__get__(e)  # IronPython: Name is hidden on ElementType
    except Exception:
        try:
            return e.Name
        except Exception:
            return ""


# ---------------------------------------------------------------- input

def corridor_segments_mm(curve_elements):
    """Model lines -> [((x, y), (x, y))] in mm, in the order given.

    Raises ValueError for arcs or other non-straight curves.
    """
    segs = []
    for el in curve_elements:
        curve = el.GeometryCurve
        if curve.GetType().Name != "Line":
            raise ValueError("only straight lines are supported for now (element {0} is a {1})".format(
                el.Id, curve.GetType().Name))
        a, b = curve.GetEndPoint(0), curve.GetEndPoint(1)
        segs.append(((ft2mm(a.X), ft2mm(a.Y)), (ft2mm(b.X), ft2mm(b.Y))))
    return segs


# ---------------------------------------------------------------- types

class TypeSet(object):
    """The Revit type (and system type) each service will be created with."""

    def __init__(self, type_id, system_id=None):
        self.type_id = type_id
        self.system_id = system_id


def _pick(elements, name, what, warnings, service_id):
    if not elements:
        raise ValueError("{0}: the model has no {1} loaded".format(service_id, what))
    if name:
        for e in elements:
            if element_name(e).lower() == name.lower():
                return e
        warnings.append("{0}: no {1} named '{2}', using '{3}'".format(
            service_id, what, name, element_name(elements[0])))
    return elements[0]


def _of_class(doc, cls):
    return list(FilteredElementCollector(doc).OfClass(cls).ToElements())


def resolve_types(doc, services):
    """Map service id -> TypeSet. Returns (types, warnings). Raises ValueError if a kind has no type at all."""
    warnings = []
    duct_types = _of_class(doc, DuctType)

    def duct_shape(shape):
        out = []
        for t in duct_types:
            try:
                if t.Shape == shape:
                    out.append(t)
            except Exception:
                out.append(t)
        return out

    pools = {
        "duct": (duct_shape(ConnectorProfileType.Rectangular), "rectangular duct type",
                 _of_class(doc, MechanicalSystemType), "duct system type"),
        "round_duct": (duct_shape(ConnectorProfileType.Round), "round duct type",
                       _of_class(doc, MechanicalSystemType), "duct system type"),
        "pipe": (_of_class(doc, PipeType), "pipe type",
                 _of_class(doc, PipingSystemType), "piping system type"),
        "tray": (_of_class(doc, CableTrayType), "cable tray type", None, None),
        "conduit": (_of_class(doc, ConduitType), "conduit type", None, None),
    }

    types = {}
    for s in services:
        type_pool, type_what, sys_pool, sys_what = pools[s.kind]
        t = _pick(type_pool, s.type_name, type_what, warnings, s.id)
        sys_id = None
        if sys_pool is not None:
            sys_id = _pick(sys_pool, s.system, sys_what, warnings, s.id).Id
        types[s.id] = TypeSet(t.Id, sys_id)
    return types, warnings


# ---------------------------------------------------------------- creation

def _set(el, bip, value_mm):
    p = el.get_Parameter(bip)
    if p is not None and not p.IsReadOnly:
        p.Set(mm2ft(value_mm))


def _tag(el, service_id):
    p = el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if p is not None and not p.IsReadOnly:
        p.Set(TAG_PREFIX + service_id)


def _create_segment(doc, svc, ts, level, p1, p2):
    k = svc.kind
    if k in ("duct", "round_duct"):
        el = Duct.Create(doc, ts.system_id, ts.type_id, level.Id, p1, p2)
        if k == "duct":
            _set(el, BuiltInParameter.RBS_CURVE_WIDTH_PARAM, svc.width)
            _set(el, BuiltInParameter.RBS_CURVE_HEIGHT_PARAM, svc.height)
        else:
            _set(el, BuiltInParameter.RBS_CURVE_DIAMETER_PARAM, svc.width)
    elif k == "pipe":
        el = Pipe.Create(doc, ts.system_id, ts.type_id, level.Id, p1, p2)
        _set(el, BuiltInParameter.RBS_PIPE_DIAMETER_PARAM, svc.width)
    elif k == "tray":
        el = CableTray.Create(doc, ts.type_id, p1, p2, level.Id)
        _set(el, BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM, svc.width)
        _set(el, BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM, svc.height)
    elif k == "conduit":
        el = Conduit.Create(doc, ts.type_id, p1, p2, level.Id)
        _set(el, BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM, svc.width)
    else:
        raise ValueError("unknown kind " + k)
    _tag(el, svc.id)
    return el


def _free_connector_near(el, pt):
    best, best_d = None, None
    for c in el.ConnectorManager.Connectors:
        if c.IsConnected:
            continue
        d = c.Origin.DistanceTo(pt)
        if best is None or d < best_d:
            best, best_d = c, d
    return best


def to_xyz(p_mm, level_elev_ft):
    return XYZ(mm2ft(p_mm[0]), mm2ft(p_mm[1]), level_elev_ft + mm2ft(p_mm[2]))


class BuildReport(object):
    def __init__(self):
        self.segments = 0
        self.elbows = 0
        self.failures = []  # (service id, message)


def build_runs(doc, runs, level, types):
    """Create every run's segments and join them with elbows. Call inside a transaction."""
    report = BuildReport()
    z0 = level.ProjectElevation
    for run in runs:
        svc = run.service
        pts = [to_xyz(p, z0) for p in run.points]
        elements = []
        try:
            for a, b in zip(pts[:-1], pts[1:]):
                elements.append(_create_segment(doc, svc, types[svc.id], level, a, b))
                report.segments += 1
        except Exception as ex:
            report.failures.append((svc.id, "could not create segment: {0}".format(ex)))
            continue
        doc.Regenerate()
        for i in range(1, len(elements)):
            corner = pts[i]
            try:
                c1 = _free_connector_near(elements[i - 1], corner)
                c2 = _free_connector_near(elements[i], corner)
                fitting = doc.Create.NewElbowFitting(c1, c2)
                _tag(fitting, svc.id)
                report.elbows += 1
            except Exception as ex:
                report.failures.append((svc.id, "elbow at corner {0} failed: {1}".format(i, ex)))
    return report


# ---------------------------------------------------------------- clean-up

def find_previous(doc):
    """Element ids this tool created earlier (by the Comments tag)."""
    cats = List[BuiltInCategory](TAGGED_CATEGORIES)
    found = []
    collector = FilteredElementCollector(doc).WherePasses(
        ElementMulticategoryFilter(cats)).WhereElementIsNotElementType()
    for el in collector:
        p = el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        v = p.AsString() if p is not None else None
        if v and v.startswith(TAG_PREFIX):
            found.append(el.Id)
    return found


def delete_ids(doc, ids):
    if ids:
        doc.Delete(List[ElementId](ids))


# ---------------------------------------------------------------- check section

def create_check_section(doc, path_mm, level, corridor_width, top_mm, name, depth_mm=1000.0):
    """Section across the middle of the first corridor segment, looking along the path.

    The reference (left) wall shows on the left of the view.
    """
    vft = None
    for t in _of_class(doc, ViewFamilyType):
        if t.ViewFamily == ViewFamily.Section:
            vft = t
            break
    if vft is None:
        raise ValueError("no section view type in the model")

    z = level.ProjectElevation
    a = XYZ(mm2ft(path_mm[0][0]), mm2ft(path_mm[0][1]), z)
    b = XYZ(mm2ft(path_mm[1][0]), mm2ft(path_mm[1][1]), z)
    d = b.Subtract(a).Normalize()

    t = Transform.Identity
    t.Origin = a.Add(b).Multiply(0.5)
    t.BasisZ = d.Negate()                    # towards the viewer: the view looks along d
    t.BasisY = XYZ.BasisZ
    t.BasisX = XYZ.BasisZ.CrossProduct(t.BasisZ)

    half = mm2ft(corridor_width / 2.0 + 500.0)
    box = BoundingBoxXYZ()
    box.Transform = t
    box.Min = XYZ(-half, mm2ft(-300.0), -mm2ft(depth_mm))
    box.Max = XYZ(half, mm2ft(top_mm + 500.0), 0)

    view = ViewSection.CreateSection(doc, vft.Id, box)
    for i in range(50):
        try:
            view.Name = name if i == 0 else "{0} ({1})".format(name, i + 1)
            break
        except Exception:
            continue
    return view
