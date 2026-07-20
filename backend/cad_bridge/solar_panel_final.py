import cadquery as cq

# Dimensions in mm
panel_width = 1000
panel_height = 600
frame_thickness = 30
frame_width = 20
bevel_size = 2
cell_width = 80
cell_height = 50
cell_spacing_x = 10
cell_spacing_y = 10
num_rows = 6
num_cols = 10

# --- Frame ---
frame = cq.Workplane("XY").rect(panel_width, panel_height).extrude(frame_thickness)

# Cut out the inner opening
frame = (frame
         .faces(">Z")
         .workplane()
         .rect(panel_width - 2*frame_width, panel_height - 2*frame_width)
         .cutBlind(-frame_thickness))

# Chamfer only the outer top edges (filter by distance from origin)
outer_edges = frame.faces(">Z").edges().filter(
    lambda e: (e.Center().x**2 + e.Center().y**2) > 1
)
frame = outer_edges.chamfer(bevel_size)

# --- Cells (full 6x10 grid, perfectly centered) ---
# Total size of the cell block (including gaps)
total_cells_width = num_cols * cell_width + (num_cols - 1) * cell_spacing_x
total_cells_height = num_rows * cell_height + (num_rows - 1) * cell_spacing_y

# Starting X/Y for the bottom‑left cell (centered inside the opening)
start_x = -panel_width/2 + frame_width + (panel_width - 2*frame_width - total_cells_width)/2 + cell_width/2
start_y = -panel_height/2 + frame_width + (panel_height - 2*frame_width - total_cells_height)/2 + cell_height/2

cells = cq.Workplane("XY")
cell_count = 0

for row in range(num_rows):
    for col in range(num_cols):
        x = start_x + col * (cell_width + cell_spacing_x)
        y = start_y + row * (cell_height + cell_spacing_y)
        
        cell = (cq.Workplane("XY")
                .rect(cell_width, cell_height)
                .extrude(frame_thickness - 1)  # slightly thinner than frame
                .translate((x, y, 0)))
        cells = cells.union(cell)
        cell_count += 1

# Combine frame and cells
result = frame.union(cells)

# Export
cq.exporters.export(result, "solar_panel_final.stl")
print(f"✅ solar_panel_final.stl generated with {cell_count} cells.")
