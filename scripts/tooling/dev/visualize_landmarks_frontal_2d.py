"""
Generate frontal 2D-style view of Sarah Tester landmarks.
Y-axis: top to bottom (vertical)
X-axis: left to right (horizontal)
Z-axis: front to back (toward/away from viewer)
View: person facing camera, standing upright (looks like 2D projection)
"""

import json
import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
import trimesh
from pathlib import Path

# Paths
MESH_PATH = r"c:\Users\bassey\Documents\first genesis projects\aura\scripts\outputs\track_b_samples_2026-07-06\sarah_tester_jun12_1_pose01\mesh.obj"
LANDMARKS_PATH = r"c:\Users\bassey\Documents\first genesis projects\aura\scripts\outputs\landmarks\Sarah Tester Jun12 (1)\Sarah Tester Jun12 (1)_landmarks.json"
OUTPUT_DIR = r"c:\Users\bassey\Documents\first genesis projects\aura\my docs\copilot\2026-07-09\Sarah_Tester_Landmark_Plots"

# Create output directory
Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

# Load mesh
print(f"Loading mesh: {MESH_PATH}")
mesh = trimesh.load(MESH_PATH)
vertices = mesh.vertices
faces = mesh.faces

# Load landmarks
print(f"Loading landmarks: {LANDMARKS_PATH}")
with open(LANDMARKS_PATH, 'r') as f:
    landmarks_data = json.load(f)

# Extract landmarks
landmarks = {}
landmarks_dict = landmarks_data.get('landmarks', {})
for name, coords_list in landmarks_dict.items():
    coords = np.array(coords_list)  # Already [x, y, z] in meters
    landmarks[name] = coords
    print(f"  {name}: {coords}")

# Landmark order
LANDMARK_ORDER = [
    'suprasternal_notch',
    'imf_midpoint',
    'imf_left',
    'imf_right',
    'nipple_left',
    'nipple_right',
    'nipple_midpoint',
    'uPA_left',
    'uPA_right',
    'mal_left',
    'mal_right',
    'shoulder_left',
    'shoulder_right'
]

print(f"\nGenerating frontal 2D-style view for {len(LANDMARK_ORDER)} landmarks...")

plot_count = 0
for idx, landmark_name in enumerate(LANDMARK_ORDER):
    if landmark_name not in landmarks:
        print(f"Warning: {landmark_name} not found in landmarks data")
        continue
    
    landmark_coord = landmarks[landmark_name]
    
    # Create figure
    fig = plt.figure(figsize=(12, 10))
    ax = fig.add_subplot(111, projection='3d')
    
    # Plot mesh in light gray
    ax.plot_trisurf(vertices[:, 0], vertices[:, 1], vertices[:, 2],
                    triangles=faces, alpha=0.15, edgecolor='none', color='lightgray')
    
    # Plot all landmarks as small points
    for name, coord in landmarks.items():
        if name == landmark_name:
            continue  # Skip the current landmark (plot separately)
        ax.scatter(*coord, s=30, c='gray', alpha=0.3, marker='o')
    
    # Plot current landmark as red dot
    ax.scatter(*landmark_coord, s=60, c='red', marker='o', 
               edgecolors='darkred', linewidth=1.5, label=landmark_name, zorder=10)
    
    # Set labels and title
    ax.set_xlabel('X (Left-Right)', fontsize=11)
    ax.set_ylabel('Y (Top-Bottom)', fontsize=11)
    ax.set_zlabel('Z (Front-Back)', fontsize=11)
    ax.set_title(f'Landmark {idx + 1} / 13: {landmark_name}\n({landmark_coord[0]:.4f}, {landmark_coord[1]:.4f}, {landmark_coord[2]:.4f}) — Frontal 2D View',
                 fontsize=12, fontweight='bold')
    
    # Add legend
    ax.legend(loc='upper right', fontsize=10)
    
    # Set equal aspect ratio for better visualization
    max_range = np.array([vertices[:, 0].max() - vertices[:, 0].min(),
                          vertices[:, 1].max() - vertices[:, 1].min(),
                          vertices[:, 2].max() - vertices[:, 2].min()]).max() / 2.0
    
    mid_x = (vertices[:, 0].max() + vertices[:, 0].min()) * 0.5
    mid_y = (vertices[:, 1].max() + vertices[:, 1].min()) * 0.5
    mid_z = (vertices[:, 2].max() + vertices[:, 2].min()) * 0.5
    
    ax.set_xlim(mid_x - max_range, mid_x + max_range)
    ax.set_ylim(mid_y - max_range, mid_y + max_range)
    ax.set_zlim(mid_z - max_range, mid_z + max_range)
    
    # Set camera angle: frontal 2D-style view
    # elev=0: horizontal view, azim=0: looking along Z-axis (person facing camera)
    ax.view_init(elev=0, azim=0)
    
    # Save figure
    output_path = Path(OUTPUT_DIR) / f"{idx + 1:02d}_frontal_2d_landmark_{landmark_name.replace(' ', '_')}.png"
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    plot_count += 1
    print(f"  [{plot_count:2d}/{len(LANDMARK_ORDER)}] Saved: {output_path.name}")

print(f"\nAll {plot_count} frontal 2D-style plots saved to: {OUTPUT_DIR}")
print("View: Person standing upright, facing camera (2D-like projection)")
