# UnreelPrompt Studio — Master Production Rulebook

This rulebook governs **every AI model and post-production stage** in UnreelPrompt Studio's unified video generation pipeline (`Director Spec Planning`, `FLUX.1-Krea-dev`, `FLUX.1-Kontext-dev`, `Qwen3-TTS`, `LTX-2.5`, and `FFmpeg` Finishing). Its rules are enforced programmatically via [rulebook.py](../backend/app/pipeline/rulebook.py) so every future video avoids the recurring failure modes of multi-model AI video generation.

---

## 1. Camera Blocking & Physical Space Geometry (Script + Image Models)

1. **Unambiguous Spatial Placement:** Never describe multi-character seating or room layouts ambiguously (e.g., *"across the aisle"* can place two people in consecutive rows instead of side-by-side).
   - For **side-by-side seated scenes** (airplane, car, couch, bench, theater), explicitly anchor the camera **straight in front looking squarely back at both chests/faces on the same horizontal plane**, specifying exactly what is to the **far left** (e.g., open aisle) and **far right** (e.g., single window/wall edge).
2. **Unified Scene Keyframes:** When characters are freshly invented (no uploaded personal photos), render the opening still directly in `FLUX.1-Krea-dev` as one unified photograph so lighting, color temperature, and room geometry are 100% physically consistent. Reserve `FLUX.1-Kontext-dev` for compositing user-uploaded character/product reference photos.
3. **Never Face-Lock an In-World Crowd Caller to the Camera:** When a character calls out to a crowd or addresses people in a room/aisle (e.g., a flight attendant asking passengers for help), position them at a **three-quarter back/side or angled profile facing the actual people in the scene**, NOT staring dead-center into the camera lens.
4. **Show the Stakes Visually:** If dialogue references an event or person (e.g., a passenger having a medical emergency), visibly establish that subject in frame so the audience immediately understands the scene without guesswork.

---

## 2. Eye-Line & Camera-Look Discipline (LTX-2.5 Video Model)

1. **Strict In-Scene Eye-Lines During Dialogue:** While characters talk to one another, their eyes stay locked strictly on each other or on in-scene objects—**never snapping toward or staring at the camera lens**.
2. **Isolate Fourth-Wall Camera Looks into Dedicated Silent Reaction Clips:** Never mix `"looks/stares into the camera"` inside the same clip prompt as a dialogue line. Video models propagate `"into the camera"` across the entire clip and across *both* actors from frame 1.
   - If you want a comedic *The Office*-style camera stare, put it in its own short **2.5–3.5s silent beat clip** (`use_previous_frame=true`, no `dialogue`, `allow_camera_look=true`) immediately after the punchline clip.

---

## 3. Continuous Living Acting & Anti-Mannequin Rule (LTX-2.5 Video Model)

1. **Zero Frozen Listeners:** Never describe a non-speaking character simply as *"sits still"* or *"mouth closed"*. Always direct continuous subtle life on every visible person in frame: natural blinking, steady breathing, micro head tilts, eyebrow tension, slow head shakes, or subtle glances—while keeping their lips naturally closed so they don't phantom-speak.
2. **Calm, Natural Hands (Zero Face-Level Gestures):** Fast hand gestures near faces/chins cause multi-finger smears and disembodied hands in diffusion video. Keep hands resting naturally down (in laps, on armrests, on a seatback, or below chest level) unless a slow, clearly grounded prop interaction is essential.
3. **Stable Background Extras:** Keep background passengers/bystanders softly blurred (shallow depth of field) with subtle natural seated motion—avoid crowded fast camera pans that cause background people to pop in or morph.

---

## 4. Voice Casting, Acting & Pacing (Qwen3-TTS Audio-First Engine)

1. **Ground Adult Vocal Registers:** In `VoiceDesign`, intense emotional words (*"screaming"*, *"panicked"*, *"urgent loud"*) can push female voices into shrill/cartoon/childlike pitches. Always pair urgency with an explicit grounded adult register (e.g., *"grounded 32-year-old adult woman, warm clear alto/mezzo-soprano voice, realistic human timbre, never shrill or childlike"*).
2. **Conversational Pace Over Theatrical Pauses:** Direct brisk, natural conversational cadence rather than slow audiobook/trailer pacing. Avoid stacking excessive ellipses (`...`) or dramatic breaks inside dialogue—short-form viral comedy hits hardest at **18–26 seconds total**.
3. **One Voice Anchor Per Speaker:** Let `VoiceDesign` establish each speaker on their first line, then automatically lock every subsequent line by that speaker via `Qwen3-TTS Base VoiceClone` (`ref_audio_key` + `ref_text`) so voice timbre never shifts between clips.
4. **Trim Dead Air & Keep Tight Seams:** Automatically strip dead leading/trailing silence from raw TTS WAVs and use crisp seam buffers (`lead_in_seconds ≈ 0.12–0.18s`, `tail_seconds ≈ 0.25–0.40s`), reserving longer tails (`1.0–2.5s`) strictly for intentional silent holds.

---

## 5. Post-Production Soundscape, Room Glue & Captions (FFmpeg Engine)

1. **Never Ship Studio-Dry Digital Silence:** Always layer an environment-matched stereo ambient bed (`ambient_sound`: `airplane_cabin`, `room_tone`, `cafe`, `office`, `city_street`, `rain`, etc.) at ~`-39` to `-42 dBFS` RMS so clip seams disappear and silent beats feel recorded on location.
2. **Subtle Room Acoustic Glue:** Apply ultra-light early-reflection room ambiance (`4–6%` wet, band-limited) to TTS dialogue so voices sit organically inside the physical room/cabin without sounding echoey or muddy.
3. **Authentic Scene SFX Cues:** Anchor subtle environment cues (`sfx_cues`, e.g., `airplane_chime`, `cabin_commotion`) at exact clip timestamps—never add cheesy sitcom laugh tracks.
4. **Word-Timed Social Captions:** For dialogue-driven vertical shorts (`9:16`), automatically burn crisp, high-contrast 2–4 word `.ass` captions aligned to the actual TTS speech envelope inside the lower-third social safe zone (above TikTok/Reels/Shorts bottom UI).
5. **Exact Platform Specs & Locked A/V Sync:** Center-crop to exact `1080×1920` (or `1920×1080`), lock each clip's audio length to its exact `ffprobe` video duration before interleaved `concat`, normalize loudness, and output `48000 Hz` stereo AAC.
