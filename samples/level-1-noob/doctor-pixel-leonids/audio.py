"""Generate Doctor Pixel's local narration, score, and effects."""
import json
from pathlib import Path
import sys
import wave

from kokoro_onnx import Kokoro
import numpy as np

PILOT=Path(__file__).resolve().parent
ROOT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else PILOT
STORY=json.loads((ROOT/"story.json").read_text(encoding="utf-8"))
PRESET=json.loads((PILOT/"doctor-pixel-voice.json").read_text(encoding="utf-8"))
RATE=PRESET["mix_sample_rate_hz"]
mix=np.zeros((STORY["duration"]*RATE,2),dtype=np.float32)
rng=np.random.default_rng(1833)
music_gain=STORY.get("music_gain",1)
effects_gain=STORY.get("effects_gain",1)


def layer(at,signal,pan=0):
    index=round(at*RATE)
    if index>=len(mix):
        return
    signal=signal[:len(mix)-index]
    mix[index:index+len(signal)]+=signal[:,None]*np.sqrt(((1-pan)/2,(1+pan)/2))


def pluck(at,hz,duration,amp):
    t=np.arange(round(duration*RATE))/RATE
    envelope=np.minimum(1,t*90)*np.minimum(1,(duration-t)*8)*np.exp(-t*4.8)
    layer(at,amp*(np.sin(2*np.pi*hz*t)+.19*np.sin(4*np.pi*hz*t))*envelope,.12)


for i,at in enumerate(np.arange(.13,STORY["duration"]-.3,.45)):
    chord=((130.81,196,261.63,329.63),(110,164.81,220,261.63),
           (87.31,130.81,174.61,220),(98,146.83,196,246.94))[(i//8)%4]
    pluck(at,chord[(0,2,1,3,0,2,1,2)[i%8]],.73,music_gain*(.037 if i%8==0 else .023))
effects=[(2.35,470),(4.11,540),(5.33,680),(7.2,900),(12.1,390),(16,590),
         (20.52,730),(23.0,510),(29.17,680),(29.58,760),(30.04,850),(31.1,430)]
if ROOT!=PILOT:
    effects=[(max(.07,at-.11),440+(index%4)*135) for index,(at,_) in enumerate(STORY["lines"])]
for at,pitch in effects:
    pluck(at,pitch,.32,.079*effects_gain)
for at in ((2.8,5.19,15.87,20.32,25.38) if ROOT==PILOT else (3.6,24.72,30.74,42.2)):
    t=np.arange(round(.62*RATE))/RATE
    wavelet=np.sin(2*np.pi*(280*t+650*t*t))
    layer(at,effects_gain*(.025*wavelet+.042*rng.normal(0,1,len(t)))*np.sin(np.pi*t/.62)**3,-.21)

folder=PILOT.parents[2]/"data"/"models"/"kokoro"
tts=Kokoro(str(folder/"kokoro-v1.0.onnx"),str(folder/"voices-v1.0.bin"))
cues=[]
lines=STORY["lines"]
for i,(at,text) in enumerate(lines):
    voice,sample_rate=tts.create(text,voice=PRESET["voice"],speed=PRESET["speed"],lang=PRESET["language"])
    voice=np.asarray(voice).ravel()
    active=np.flatnonzero(np.abs(voice)>.014)
    assert len(active)
    voice=voice[max(0,active[0]-200):min(len(voice),active[-1]+800)]
    slot=(lines[i+1][0] if i+1<len(lines) else STORY["duration"])-at-.17
    desired=min(len(voice)/sample_rate,slot)
    assert len(voice)/sample_rate/desired<1.25,(text,slot)
    rendered=np.interp(np.linspace(0,len(voice)-1,round(desired*RATE)),np.arange(len(voice)),voice)
    rendered*=PRESET["narration_peak"]/max(np.max(np.abs(rendered)),.01)
    fade=min(225,len(rendered)//4)
    rendered[:fade]*=np.linspace(0,1,fade)
    rendered[-fade:]*=np.linspace(1,0,fade)
    layer(at,rendered)
    label=text.replace("eighteen thirty-three","1833")
    cues.append({"start":at,"end":at+desired+.14,"text":label})
    print(i+1,at,round(at+desired,2),flush=True)

mix*=np.minimum(1,(STORY["duration"]-np.arange(len(mix))/RATE)/1.2)[:,None]
peak=float(np.max(np.abs(mix)))
with wave.open(str(ROOT/"Doctor Pixel Mix.wav"),"wb") as out:
    out.setnchannels(2)
    out.setsampwidth(2)
    out.setframerate(RATE)
    out.writeframes(np.round(mix*(PRESET["final_mix_peak"]/peak)*32767).astype("<i2").tobytes())


def srt(seconds):
    seconds,millis=divmod(round(seconds*1000),1000)
    return f"00:{seconds//60:02d}:{seconds%60:02d},{millis:03d}"


(ROOT/"Doctor Pixel Captions.srt").write_text("\n\n".join(
    f'{i}\n{srt(line["start"])} --> {srt(line["end"])}\n{line["text"]}'
    for i,line in enumerate(cues,1))+"\n",encoding="utf-8")
(ROOT/"audio-report.json").write_text(json.dumps({"voice":PRESET["voice"],"cues":cues},indent=2),encoding="utf-8")
