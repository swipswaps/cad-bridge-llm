#!/usr/bin/env python3
# ============================================================================
# solar_panel_detailed.py – parametric solar panel with frame, cells, busbars.
#
# Features:
#   - Glass sheet (centered, slightly smaller than panel)
#   - Aluminium frame with 45° chamfer on top outer edge
#   - 6×10 array of solar cells (156 mm each, 3 mm gaps)
#   - 3 vertical busbars (silver strips) on top of cells
#   - Junction box on the back (100×80×20 mm, offset 100 mm from top)
#   - Exports as smooth STL (tolerance 0.001)
#
# All dimensions are top‑level variables – tweak and rerun.
#
# Usage: python3 solar_panel_detailed.py
# Output: solar_panel.stl (view with f3d)
# ============================================================================

import cadquery as cq

# ===== PARAMETERS (all in mm) ================================================
panel_width = 1762
panel_height = 1134
panel_thickness = 35          # total thickness (frame + glass)
frame_width = 35              # width of the frame profile
frame_thickness = 5           # thickness of the aluminium frame (Z)
glass_thickness = 4
cell_size = 156               # typical 6‑inch cell
cell_gap = 3                  # gap between cells
num_cols = 6
num_rows = 10
busbar_width = 3
busbar_thickness = 0.5
junction_box_w = 100
junction_box_d = 80
junction_box_h = 20
bevel_size = 2                # 45° chamfer size on frame top edge
tolerance = 0.001             # STL mesh density (smaller = smoother)

# ===== Glass sheet ===========================================================
glass = cq.Workplane("XY").box(
    panel_width - 2 * frame_width,
    panel_height - 2 * frame_width,
    glass_thickness
)

# ===== Frame (rectangular ring) ==============================================
outer = cq.Workplane("XY").rect(panel_width, panel_height)
inner = cq.Workplane("XY").rect(
    panel_width - 2 * frame_width,
    panel_height - 2 * frame_width
)
frame = outer.cut(inner).extrude(frame_thickness)

# Chamfer the top outer edge (45° bevel)
frame = frame.faces(">Z").edges(
    cq.Selectors.NearestToPointSelector((0, 0, frame_thickness))
).chamfer(bevel_size)

# ===== Cell grid =============================================================
cells = cq.Workplane("XY")
start_x = -(num_cols - 1) * (cell_size + cell_gap) / 2
start_y = -(num_rows - 1) * (cell_size + cell_gap) / 2
for i in range(num_cols):
    for j in range(num_rows):
        x = start_x + i * (cell_size + cell_gap)
        y = start_y + j * (cell_size + cell_gap)
        cell = cq.Workplane("XY").rect(cell_size, cell_size).extrude(0.2)
        cell = cell.translate((x, y, glass_thickness))  # on top of glass
        cells = cells.union(cell)

# ===== Busbars (3 vertical strips) ===========================================
busbar_spacing = panel_width / 4  # approx 440 mm
busbars = cq.Workplane("XY")
for x in [-busbar_spacing, 0, busbar_spacing]:
    bb = cq.Workplane("XY").rect(busbar_width, panel_height - 2 * frame_width)
    bb = bb.extrude(busbar_thickness)
    bb = bb.translate((x, 0, glass_thickness + 0.2))  # just above cells
    busbars = busbars.union(bb)

# ===== Junction box (back side) ==============================================
jb = (
    cq.Workplane("XY")
    .box(junction_box_w, junction_box_d, junction_box_h)
    .translate((
        0,
        -panel_height / 2 + 100,
        -panel_thickness / 2 - junction_box_h / 2
    ))
)

# ===== Assemble ==============================================================
panel = frame.union(glass.translate((0, 0, frame_thickness)))
panel = panel.union(cells)
panel = panel.union(busbars)
panel = panel.union(jb)

# ===== Export (smooth) =======================================================
cq.exporters.export(panel, "solar_panel.stl", tolerance=tolerance)
print(f"✅ solar_panel.stl generated (tolerance={tolerance})")
