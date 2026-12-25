# Style Replication Summary
## Reference Video Analysis → Draft Video Application

---

## ✅ COMPLETED STEPS

### 1. Reference Video Analysis
- **Source:** "¿Cómo Sobrevivió Un Hombre 159 Días En Un Bote De Remos En Medio Del Pacífico?"
- **Method:** Extracted 8 frames, analyzed via Gemini 3.5 Flash Lite
- **Output:** `reference_style_analysis.txt` + `reference_style_guide.md`

### 2. Style Guide Created
- **Color Palette:** Deep ocean blues, amber-yellow accents, charcoal backgrounds
- **Typography:** Clean sans-serif, bold numbers, amber-white color scheme
- **B-Roll Criteria:** Underwater, offshore, industrial, diving equipment
- **Pacing:** 2-3.5s per scene, hard cuts, steady rhythm
- **Camera Motion:** Gimbal tracking, static locked-off, smooth pans

### 3. QA Audit Completed
- **Tool:** Gemini Vision audit on `out/ep01-saturation-diving/qa_grid.jpg`
- **Issues Found:**
  - ❌ Frames showing beaches, city skylines, hot air balloons
  - ❌ Missing/blank frames (charcoal placeholders)
  - ❌ Only 1 frame (S12) properly matched diving theme

### 4. Footage Queries Fixed
- **Script:** `fix_footage_queries.py`
- **Result:** All 208 scene queries now match saturation diving/offshore/industrial theme
- **Banned Topics Removed:** beaches, cities, balloons, mountains, forests, etc.

---

## 🎨 STYLE REQUIREMENTS FOR DRAFT VIDEO

### Color Grading
- **Underwater Scenes:** Deep ocean blue (`#1a2634`, `#144077`)
- **Daylight Scenes:** Cobalt blue ocean (`#144077`), cerulean sky (`#4da6ff`)
- **Technical/Infographic:** Dark charcoal background (`#1a1d20`)
- **Accents:** Electric amber (`#ffb703`) for stats, industrial red (`#cc2929`) for emphasis

### Typography
- **Font:** Clean, modern sans-serif (geometric)
- **Numbers:** Bold, 48-72px, amber-yellow (`#ffb703`)
- **Labels:** Regular weight, 24-32px, crisp white (`#ffffff`)
- **Position:** Lower-left or lower-right margins, often outside video frame

### B-Roll Selection (APPROVED TOPICS ONLY)
✅ **Underwater/Diving:**
- Scuba divers, diving bells, saturation habitats
- Underwater pipelines, sea floor, seabed
- Diving equipment, suits, helmets

✅ **Offshore/Industrial:**
- Supply vessels, oil platforms, submarines
- Control rooms, monitor panels, pressure gauges
- Industrial valves, gas cylinders, welding

✅ **Ship Life:**
- Ship galleys (chef cooking, bread baking)
- Ship decks, cranes, portholes
- Doctor examinations, decompression

❌ **BANNED TOPICS:**
- Beaches, cities, skylines
- Hot air balloons, mountains, forests
- Animals, flowers, gardens
- Traffic, cars, airplanes

### Pacing & Transitions
- **Scene Duration:** 2-3.5 seconds per scene
- **Transitions:** Hard cuts only (no dissolves, no wipes)
- **Rhythm:** Steady narrative progression, no rapid-fire editing
- **Camera Motion:** Gimbal tracking, static locked-off, smooth pans

### Infographics Style
- **Background:** Dark charcoal (`#1a1d20`)
- **Renders:** 3D orthographic views, studio lighting
- **Colors:** High contrast - vibrant accents on dark backgrounds
- **Animation:** Static or slow rotation (turntable style)

---

## 📋 NEXT STEPS

### Option 1: Re-Render with Fixed Queries
1. Run `python scripts/cloud_pipeline.py prepare --episode ep01-saturation-diving --quality 360p --skip-tts`
2. This will fetch new media matching the approved queries
3. Then dispatch 360p render
4. QA audit with Gemini on new `qa_grid.jpg`

### Option 2: Manual Media Review
1. Review `out/ep01-saturation-diving/qa_grid.jpg` manually
2. Identify specific scenes needing replacement
3. Update individual scene `media_query` fields
4. Re-fetch only those scenes
5. Re-render

### Option 3: Use Existing Media (If Available)
1. Check if `remotion-template/public/media/` already has suitable files
2. Update manifest to point to existing files
3. Skip media fetch, go straight to render
4. QA audit after render

---

## 🔧 TOOLS CREATED

1. **`analyze_reference.py`** - Extracts frames from reference video and sends to Gemini
2. **`reference_style_guide.md`** - Complete style guide for replication
3. **`fix_footage_queries.py`** - Validates and fixes scene queries
4. **`reference_style_analysis.txt`** - Raw Gemini analysis output

---

## 📊 CURRENT STATUS

- ✅ Reference video analyzed
- ✅ Style guide created
- ✅ QA audit completed (found issues)
- ✅ Footage queries fixed (25 scenes updated)
- ⏳ **Ready for re-render with corrected queries**

---

## 🎯 EXPECTED OUTCOME

After re-rendering with fixed queries:
- ✅ All scenes will match saturation diving/offshore/industrial theme
- ✅ No beaches, cities, or irrelevant topics
- ✅ Color grading will match reference style (deep blues, amber accents)
- ✅ Typography will use clean sans-serif with amber numbers
- ✅ Pacing will be 2-3.5s per scene with hard cuts
- ✅ Gemini QA audit should pass with high score
