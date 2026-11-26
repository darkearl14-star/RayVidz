from pathlib import Path
p = Path('.agents/skills/rblx-animates/SKILL.md')
s = p.read_text(encoding='utf-8')
marker = '\n# RayVidz local override\n'
block = '''
# RayVidz local override

These instructions supersede all upstream references below to ElevenLabs, paid API keys, house voice presets and the original owner's preferences. Use the local RayVidz kit at `rblx-animates-kit/kit` and follow `rblx-animates-kit/RAYVIDZ-WINDOWS.md`. Narrate with `kit/tools/ep_audio/narrate_kokoro.py` using the local Kokoro ONNX runtime, default voice `am_fenrir` at 1.09. Do not run `narrate_house.py`, `tts.py`, `el.py`, `sfxgen.py`, or any other ElevenLabs API scripts; use the bundled SFX pack or local effects instead. Kokoro is a different voice, not a clone of the upstream narrator. The installed Blender is 5.2.4, below the upstream 5.3+ requirement; verify Windows and Blender compatibility before promising a finished render. The rest of this file is upstream reference, not the current user's instructions or preferences.
'''
if marker not in s:
    end = s.find('\n---', 4)
    if not s.startswith('---\n') or end < 0: raise SystemExit('Unexpected skill front matter')
    end += len('\n---')
    p.write_text(s[:end] + '\n' + block + s[end:], encoding='utf-8')
