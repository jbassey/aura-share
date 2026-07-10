"""
Organize landmark plots into 13 folders (one per landmark)
Each folder contains all viewing angles for that landmark
"""

import os
import shutil
from pathlib import Path

PLOTS_DIR = r"c:\Users\bassey\Documents\first genesis projects\aura\my docs\copilot\2026-07-09\Sarah_Tester_Landmark_Plots"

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

print(f"Organizing {len(LANDMARK_ORDER)} landmark plot folders...\n")

for idx, landmark_name in enumerate(LANDMARK_ORDER, 1):
    # Create folder for this landmark
    landmark_folder = Path(PLOTS_DIR) / f"{idx:02d}_{landmark_name}"
    landmark_folder.mkdir(exist_ok=True)
    
    print(f"[{idx:2d}/13] {landmark_name}")
    
    # Search for all files related to this landmark
    plots_dir_path = Path(PLOTS_DIR)
    
    # Patterns to match
    patterns = [
        f"*{idx:02d}*{landmark_name.replace(' ', '_')}*.png",  # Matches 01_..._landmark_suprasternal_notch.png
        f"*{landmark_name.replace(' ', '_')}*.png",  # Also match without number prefix
    ]
    
    moved_count = 0
    for pattern in patterns:
        for file_path in plots_dir_path.glob(pattern):
            if file_path.is_file():
                dest_path = landmark_folder / file_path.name
                shutil.move(str(file_path), str(dest_path))
                moved_count += 1
                print(f"         → {file_path.name}")
    
    if moved_count == 0:
        print(f"         (no plots found)")

print(f"\nOrganization complete!")
print(f"Location: {PLOTS_DIR}")
print(f"\nFolder structure:")
for idx, landmark_name in enumerate(LANDMARK_ORDER, 1):
    landmark_folder = Path(PLOTS_DIR) / f"{idx:02d}_{landmark_name}"
    if landmark_folder.exists():
        count = len(list(landmark_folder.glob("*.png")))
        print(f"  {idx:02d}_{landmark_name}/ ({count} plots)")
