#!/usr/bin/env python3
"""Create placeholder cutaway PNGs when AI generation fails."""
from pathlib import Path
from PIL import Image, ImageDraw

cutaways = [
    '01_ship_to_seabed_cross_section',
    '02_umbilical_hose_cutaway',
    '03_chamber_interior_cutaway',
    '04_soda_bottle_blood_bubbles',
    '05_diving_bell_bottom_hatch',
    '06_hot_water_suit_flow',
    '07_life_support_scrubber_loop',
]

dirs = [
    Path('D:/vd2/public/assets/cutaways'),
    Path('D:/vd2/remotion-template/public/assets/cutaways'),
]

for d in dirs:
    d.mkdir(parents=True, exist_ok=True)

for name in cutaways:
    for d in dirs:
        path = d / f'{name}.png'
        if path.exists():
            print(f'  SKIP (exists): {path}')
            continue
        img = Image.new('RGB', (1920, 1080), color=(11, 14, 20))  # #0B0E14
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, 1880, 1040], outline=(0, 210, 255), width=2)
        draw.text((960, 540), name, fill=(245, 158, 11), anchor='mm')
        img.save(path, format='PNG')
        print(f'  CREATED: {path}')

print('Done.')