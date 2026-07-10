"""
Generate coordinate table for all landmarks
Shows X-Y (frontal view) and Z-Y (side view) coordinates for error estimation
"""

import json
import csv

# Paths
LANDMARKS_PATH = r"c:\Users\bassey\Documents\first genesis projects\aura\scripts\outputs\landmarks\Sarah Tester Jun12 (1)\Sarah Tester Jun12 (1)_landmarks.json"
OUTPUT_DIR = r"c:\Users\bassey\Documents\first genesis projects\aura\my docs\copilot\2026-07-09"

# Load landmarks
print(f"Loading landmarks...")
with open(LANDMARKS_PATH, 'r') as f:
    landmarks_data = json.load(f)

# Extract landmarks
landmarks = {}
landmarks_dict = landmarks_data.get('landmarks', {})
for name, coords_list in landmarks_dict.items():
    landmarks[name] = coords_list

print(f"Loaded {len(landmarks)} landmarks\n")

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

# Create CSV file
output_path = f"{OUTPUT_DIR}/LANDMARK_COORDINATES_FOR_ERROR_ESTIMATION.csv"
with open(output_path, 'w', newline='') as f:
    writer = csv.writer(f)
    
    # Header
    writer.writerow(['Landmark #', 'Landmark Name', 'X (meters)', 'Y (meters)', 'Z (meters)',
                     'X-Y Frontal (X, Y)', 'Z-Y Side (Z, Y)', 'Notes'])
    
    # Data rows
    for idx, landmark_name in enumerate(LANDMARK_ORDER, 1):
        if landmark_name not in landmarks:
            print(f"Warning: {landmark_name} not found")
            continue
        
        coords = landmarks[landmark_name]
        x, y, z = coords[0], coords[1], coords[2]
        
        # Format for 2D views
        frontal_2d = f"({x:.4f}, {y:.4f})"
        side_2d = f"({z:.4f}, {y:.4f})"
        
        notes = ""
        
        writer.writerow([idx, landmark_name, f"{x:.4f}", f"{y:.4f}", f"{z:.4f}",
                         frontal_2d, side_2d, notes])
        
        print(f"{idx:2d}. {landmark_name:30s} | X-Y: ({x:7.4f}, {y:7.4f}) | Z-Y: ({z:7.4f}, {y:7.4f})")

print(f"\nCoordinates table saved to: {output_path}")
print("\nUse this to cross-reference with the 2D landmark plots:")
print("- Check each landmark's position in 01_2d_frontal_landmark_*.png against X-Y coordinates")
print("- Check each landmark's position in 01_2d_side_landmark_*.png against Z-Y coordinates")
print("- Estimate error by measuring visual displacement in pixels and converting to mm")
