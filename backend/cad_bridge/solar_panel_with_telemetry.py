import cadquery as cq
import datetime
import sys
from datetime import timezone

def log(msg, success=True):
    ts = datetime.datetime.now(timezone.utc).isoformat()
    status = "OK" if success else "FAIL"
    print(f"[{ts}] [{status}] {msg}", file=sys.stderr)

# --- Dimensions (defined BEFORE any logging) ---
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

# ------------------------------------------------------------------
log("Starting solar panel generation")
log(f"Dimensions: {panel_width}x{panel_height}, frame {frame_width}mm, cells {num_rows}x{num_cols}")

# --- Frame ---
log("Creating outer frame")
frame = cq.Workplane("XY").rect(panel_width, panel_height).extrude(frame_thickness)
log("Outer frame done")

# --- Inner cut ---
log("Cutting inner opening")
frame = (frame
         .faces(">Z")
         .workplane()
         .rect(panel_width - 2*frame_width, panel_height - 2*frame_width)
         .cutBlind(-frame_thickness))
log("Inner opening cut")

# --- Chamfer ---
log("Chamfering outer top edges")
outer_edges = frame.faces(">Z").edges().filter(
    lambda e: (e.Center().x**2 + e.Center().y**2) > 1
)
frame = outer_edges.chamfer(bevel_size)
log("Chamfer applied")

# --- Cell block layout ---
total_cells_width = num_cols * cell_width + (num_cols - 1) * cell_spacing_x
total_cells_height = num_rows * cell_height + (num_rows - 1) * cell_spacing_y
start_x = -panel_width/2 + frame_width + (panel_width - 2*frame_width - total_cells_width)/2 + cell_width/2
start_y = -panel_height/2 + frame_width + (panel_height - 2*frame_width - total_cells_height)/2 + cell_height/2
log(f"Cell block size: {total_cells_width:.1f} x {total_cells_height:.1f} mm")
log(f"Start position: ({start_x:.1f}, {start_y:.1f})")

# --- Generate cells ---
cells = cq.Workplane("XY")
cell_count = 0
log("Starting cell generation loop")

for row in range(num_rows):
    for col in range(num_cols):
        x = start_x + col * (cell_width + cell_spacing_x)
        y = start_y + row * (cell_height + cell_spacing_y)
        cell = (cq.Workplane("XY")
                .rect(cell_width, cell_height)
                .extrude(frame_thickness - 1)
                .translate((x, y, 0)))
        cells = cells.union(cell)
        cell_count += 1
    # Telemetry per row
    log(f"Row {row+1}/{num_rows} done – {cell_count} cells created so far")

log(f"Cell generation complete – {cell_count} cells created")

# --- Union & export ---
log("Combining frame and cells")
result = frame.union(cells)
log("Union done")

log("Exporting STL")
cq.exporters.export(result, "solar_panel_final.stl")
log(f"Export complete – file: solar_panel_final.stl ({cell_count} cells)")

print(f"✅ solar_panel_final.stl generated with {cell_count} cells.", file=sys.stdout)
