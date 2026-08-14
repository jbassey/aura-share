"""
Generate all 13 landmark plots as TRUE 2D frontal view
X axis: left-right (horizontal)
Y axis: top-bottom (vertical)
Person standing upright facing viewer
"""

import json
import numpy as np
import matplotlib.pyplot as plt
import trimesh
from pathlib import Path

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

# Extract landmarks
landmarks = {}
landmarks_dict = landmarks_data.get('landmarks', {})
for name, coords_list in landmarks_dict.items():
    coords = np.array(coords_list)
    landmarks[name] = coords

print(f"Loaded {len(landmarks)} landmarks")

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

print(f"\nGenerating {len(LANDMARK_ORDER)} TRUE 2D frontal plots...")

for idx, landmark_name in enumerate(LANDMARK_ORDER):
    if landmark_name not in landmarks:
        print(f"Warning: {landmark_name} not found")
        continue
    
    landmark_coord = landmarks[landmark_name]
    
    # Create TRUE 2D plot - X vs Y only
    fig, ax = plt.subplots(figsize=(12, 14))
    
    # Plot mesh vertices as 2D scatter (only X and Y)
    ax.scatter(vertices[:, 0], vertices[:, 1], c='lightgray', s=2, alpha=0.4)
    
    # Plot all landmarks as small dots
    for name, coord in landmarks.items():
        if name == landmark_name:
            continue
        ax.scatter(coord[0], coord[1], s=40, c='gray', alpha=0.3, marker='o')
    
    # Plot current landmark as large red dot
    ax.scatter(landmark_coord[0], landmark_coord[1], s=150, c='red', marker='o', 
               edgecolors='darkred', linewidth=2, zorder=10, label=landmark_name)
    
    # Set labels and title
    ax.set_xlabel('X (left ← → right)', fontsize=13, fontweight='bold')
    ax.set_ylabel('Y (bottom ↑ top)', fontsize=13, fontweight='bold')
    ax.set_title(f'Landmark {idx + 1}/13: {landmark_name}\n({landmark_coord[0]:.4f}, {landmark_coord[1]:.4f})',
                 fontsize=12, fontweight='bold')
    
    # Set equal aspect ratio
    ax.set_aspect('equal')
    
    # Grid
    ax.grid(True, alpha=0.2)
    
    # Add legend
    ax.legend(loc='upper right', fontsize=10)
    
    plt.tight_layout()
    output_path = Path(OUTPUT_DIR) / f"{idx + 1:02d}_2d_frontal_landmark_{landmark_name.replace(' ', '_')}.png"
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    print(f"  [{idx + 1:2d}/13] Saved: {output_path.name}")

print(f"\nAll 13 TRUE 2D frontal plots saved to: {OUTPUT_DIR}")
print("Ready for comprehensive frontal anatomical QA verification!")
