"""
Generate ONE test plot showing pure 2D frontal view:
X axis: left-right
Y axis: top-bottom (viewer looking straight at the person)
"""

import json
import numpy as np
import matplotlib.pyplot as plt
import trimesh

# Paths
MESH_PATH = r"c:\Users\bassey\Documents\first genesis projects\aura\scripts\outputs\track_b_samples_2026-07-06\sarah_tester_jun12_1_pose01\mesh.obj"
LANDMARKS_PATH = r"c:\Users\bassey\Documents\first genesis projects\aura\scripts\outputs\landmarks\Sarah Tester Jun12 (1)\Sarah Tester Jun12 (1)_landmarks.json"
OUTPUT_DIR = r"c:\Users\bassey\Documents\first genesis projects\aura\my docs\copilot\2026-07-09\Sarah_Tester_Landmark_Plots"

# Load mesh
print(f"Loading mesh...")
mesh = trimesh.load(MESH_PATH)
vertices = mesh.vertices

# Load landmarks
print(f"Loading landmarks...")
with open(LANDMARKS_PATH, 'r') as f:
    landmarks_data = json.load(f)

# Extract first landmark for test
landmark_name = 'suprasternal_notch'
landmark_coord = np.array(landmarks_data['landmarks'][landmark_name])

print(f"\nTesting: {landmark_name}")
print(f"Coordinate: {landmark_coord}")

# Create TRUE 2D plot - X vs Y only
fig, ax = plt.subplots(figsize=(14, 12))

# Plot mesh vertices as 2D scatter (only X and Y)
ax.scatter(vertices[:, 0], vertices[:, 1], c='lightgray', s=1, alpha=0.3)

# Plot landmark
ax.scatter(landmark_coord[0], landmark_coord[1], s=200, c='red', marker='o', 
           edgecolors='darkred', linewidth=2, zorder=10)

# Set labels and title
ax.set_xlabel('X (left-right)', fontsize=14, fontweight='bold')
ax.set_ylabel('Y (top-bottom)', fontsize=14, fontweight='bold')
ax.set_title('TRUE FRONTAL 2D VIEW: Person standing upright facing you\nX axis = left-right horizontal\nY axis = top-bottom vertical',
             fontsize=14, fontweight='bold')

# Set equal aspect ratio to show the body proportions correctly
ax.set_aspect('equal')

# Grid
ax.grid(True, alpha=0.3)

plt.tight_layout()
output_path = f"{OUTPUT_DIR}/TEST_FRONTAL_2D_VIEW.png"
plt.savefig(output_path, dpi=150, bbox_inches='tight')
print(f"\nSaved TRUE 2D plot: {output_path}")
plt.close()
