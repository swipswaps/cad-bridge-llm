#!/usr/bin/env python3
# ============================================================================
# solar_panel.py – parametric solar panel model with beveled frame.
#
# Creates:
#   - Glass sheet
#   - Aluminium frame with 45° chamfer on top outer edge
#   - Junction box on the back
#
# All dimensions are top‑level variables – tweak and rerun.
#
# Export: solar_panel.stl (with tolerance=0.01 for smoother triangles)
# ============================================================================

import cadquery as cq

# --- Dimensions (all in mm) -------------------------------------------------
panel_width = 1762
panel_height = 1134
panel_thickness = 35          # total thickness (frame + glass)
frame_width = 35              # width of the outer frame profile
frame_thickness = 5           # thickness of the aluminium profile
glass_thickness = 4
junction_box_w = 100
junction_box_d = 80
junction_box_h = 20
bevel_size = 3                # 45° chamfer size on frame edge

# --- Create the glass sheet -------------------------------------------------
glass = cq.Workplane("XY").box(
    panel_width - 2 * frame_width,
    panel_height - 2 * frame_width,
    glass_thickness
)

# --- Create the frame (a rectangular ring) ---------------------------------
# Outer rectangle (full panel size)
outer = cq.Workplane("XY").rect(panel_width, panel_height)
# Inner rectangle (opening for the glass)
inner = cq.Workplane("XY").rect(
    panel_width - 2 * frame_width,
    panel_height - 2 * frame_width
)
# Frame = outer - inner, extruded to frame thickness
frame = outer.cut(inner).extrude(frame_thickness)

# --- Add bevel (45° chamfer) to the top outer edge of the frame ------------
# Select the top face (Z = frame_thickness) and its outer edges
top_face = frame.faces(">Z")
# Chamfer the edges that are on the outer perimeter (nearest to center point)
# We select edges that are part of the outer rectangle (max distance from center)
frame = frame.faces(">Z").edges(cq.Selectors.NearestToPointSelector((0, 0, frame_thickness))).chamfer(bevel_size)

# --- Combine glass and frame ------------------------------------------------
# Place glass on top of the frame (Z = frame_thickness)
glass = glass.translate((0, 0, frame_thickness))
panel = frame.union(glass)

# --- Junction box (on the back, centered 100mm from the top edge) ----------
# The back is the -Z side of the panel. We place the box at the center,
# offset to be 100mm from the top edge (i.e., Y = -panel_height/2 + 100)
jb = (
    cq.Workplane("XY")
    .box(junction_box_w, junction_box_d, junction_box_h)
    .translate((
        0,
        -panel_height/2 + 100,
        -panel_thickness/2 - junction_box_h/2
    ))
)
panel = panel.union(jb)

# --- Export with tolerance for smoother STL --------------------------------
cq.exporters.export(panel, "solar_panel.stl", tolerance=0.01)

print("✅ solar_panel.stl generated")
