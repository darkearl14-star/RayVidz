"""Render Doctor Pixel's 35-second vertical Leonids pilot."""
from fractions import Fraction
from functools import lru_cache
import json
from math import cos, hypot, pi, sin
from pathlib import Path
from random import Random
import sys
from time import perf_counter
import wave

import av
import numpy as np

ROOT=Path(__file__).resolve().parent
try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ModuleNotFoundError:
    sys.path.append(str(ROOT.parent/"tools"/"rea-video"/".venv"/"Lib"/"site-packages"))
    from PIL import Image, ImageDraw, ImageFont, ImageOps

W,H,FPS,RATE,DURATION=720,1280,24,48000,35
TEAL="#84f8cf"
LILAC="#b3adff"
CREAM="#f8f3e7"
INK="#090e23"
PAPER="#b7c6e0"
GOLD="#ffd17a"
R=Image.Resampling
SOURCE_COUNT="13.8K votes"
POST="Famous 1833 Leonids when people saw 100,000 METEORS / HOUR"
CUES=json.loads((ROOT/"audio-report.json").read_text(encoding="utf-8"))["cues"]
ARTWORK_PATH=ROOT/"Reddit Artwork.jpeg"
HAS_REDDIT_ARTWORK=ARTWORK_PATH.is_file()


def procedural_sky():
    """Create an original fallback when the optional Reddit image is absent."""
    image=Image.new("RGB",(1200,800),"#091126")
    d=ImageDraw.Draw(image)
    for y in range(800):
        q=y/799
        d.line((0,y,1200,y),fill=(9+round(10*q),17+round(10*q),39+round(17*q)))
    rng=Random(1833)
    for _ in range(250):
        x,y=rng.randrange(1200),rng.randrange(620)
        r=rng.choice((1,1,2,2,3))
        color=rng.choice(("#aab9df","#dfe9ff","#778bb7"))
        d.ellipse((x-r,y-r,x+r,y+r),fill=color)
    for _ in range(42):
        x,y=rng.randrange(80,1300),rng.randrange(80,590)
        length=rng.randrange(42,155)
        d.line((x,y,x-length,y+round(length*.38)),fill=rng.choice(("#f6e7ba","#c2c9ff","#9ce6dc")),width=rng.choice((1,2,3)))
    d.polygon(((0,650),(160,548),(300,650),(466,532),(655,650),(841,560),(1030,650),(1200,550),(1200,800),(0,800)),fill="#111a2e")
    d.rectangle((0,696,1200,800),fill="#080d19")
    return image


if HAS_REDDIT_ARTWORK:
    with Image.open(ARTWORK_PATH) as art:
        historical=art.convert("RGB")
else:
    historical=procedural_sky()

SOURCE_CREDIT="Vollmy / after Jauslin" if HAS_REDDIT_ARTWORK else "Procedural meteor illustration"


@lru_cache(maxsize=24)
def font(size,face="bold"):
    name={"bold":"segoeuib.ttf","regular":"segoeui.ttf","mono":"consolab.ttf"}[face]
    return ImageFont.truetype(str(Path("C:/Windows/Fonts")/name),size)


def text(draw,pos,value,size=30,color=CREAM,anchor="la",face="bold"):
    draw.text(pos,value,font=font(size,face),fill=color,anchor=anchor)


def wrap(value,max_width,size):
    lines=[""]
    for word in value.split():
        candidate=(lines[-1]+" "+word).strip()
        if lines[-1] and font(size).getlength(candidate)>max_width:
            lines.append(word)
        else:
            lines[-1]=candidate
    return lines


def title(draw,small,main,y=179,color=TEAL):
    text(draw,(47,y),small,23,color,face="mono")
    for i,line in enumerate(main):
        text(draw,(44,y+37+i*67),line,57)


def smooth(x):
    x=max(0,min(1,x))
    return x*x*(3-2*x)


def point(a,b,q):
    return tuple(x+(y-x)*q for x,y in zip(a,b))


def tag(draw,xy,value,ink=TEAL):
    x,y=xy
    width=round(font(21,"mono").getlength(value))+28
    draw.rounded_rectangle((x,y,x+width,y+36),radius=9,fill="#172642",outline="#2d4665")
    text(draw,(x+14,y+18),value,21,ink,"lm","mono")


def cue_at(t):
    return next((i for i,val in enumerate(CUES) if val["start"]<=t<val["end"]),None)


@lru_cache(maxsize=10)
def captions(index):
    layer=Image.new("RGBA",(W,H))
    if index is None:
        return layer
    d=ImageDraw.Draw(layer)
    lines=wrap(CUES[index]["text"],595,36)
    h=48*len(lines)+33
    d.rounded_rectangle((38,1133-h,682,1133),radius=17,fill=(7,14,31,235),outline=(59,77,110,255))
    for row,line in enumerate(lines):
        text(d,(360,1133-h+18+row*48),line,36,CREAM,"mt")
    return layer


rng=Random(1833)
sparkle=[(rng.randrange(W),rng.randrange(145,1040),rng.choice((1,1,2,2,3))) for _ in range(141)]
trail_rng=Random(55)
dust=[(trail_rng.random(),trail_rng.uniform(-1,1),trail_rng.uniform(2,6),trail_rng.randrange(4)) for _ in range(210)]
shower_rng=Random(4)
shower=[(shower_rng.uniform(-.15,1.4),shower_rng.uniform(-1,1),shower_rng.uniform(180,520),
         shower_rng.uniform(36,170),shower_rng.randrange(3)) for _ in range(29)]


@lru_cache(maxsize=1)
def space():
    image=Image.new("RGBA",(W,H),INK)
    d=ImageDraw.Draw(image)
    for y in range(H):
        q=sin(pi*(y/H))**2
        d.line((0,y,W,y),fill=(9+round(q*11),14+round(q*13),35+round(q*21),255))
    for x,y,r in sparkle:
        d.rectangle((x,y,x+r,y+r),fill="#506189" if r<3 else "#8995bf")
    return image


@lru_cache(maxsize=16)
def sprite(gesture,mouth,width):
    with Image.open(ROOT/f"pixel-{gesture}-{mouth}.png") as im:
        data=im.convert("RGBA")
    assert data.getchannel("A").getbbox()
    return data.resize((width,width),R.NEAREST)


def pixel(image,t,x,y,width=260,gesture="point"):
    mouth="open" if cue_at(t) is not None and int(t*8)%4 in (0,1) else "closed"
    pose=sprite(gesture,mouth,width)
    image.alpha_composite(pose,(round(x),round(y+3*sin(t*4))))


def brand(draw):
    draw.rounded_rectangle((44,69,676,129),radius=14,fill="#101b34",outline="#354465",width=2)
    draw.rectangle((66,89,84,107),fill=TEAL)
    draw.rectangle((76,99,85,108),fill="#459987")
    text(draw,(101,99),"DOCTOR PIXEL EXPLAINS",27,CREAM,"lm","mono")
    text(draw,(652,99),"01",24,LILAC,"rm","mono")


def sky_crop(w,h,center=(.5,.40),zoom=1):
    hw=min(historical.height,historical.width*h/w)/zoom
    ww=hw*w/h
    x=min(historical.width-ww/2,max(ww/2,historical.width*center[0]))
    y=min(historical.height-hw/2,max(hw/2,historical.height*center[1]))
    return historical.resize((w,h),R.BICUBIC,box=(x-ww/2,y-hw/2,x+ww/2,y+hw/2)).convert("RGBA")


@lru_cache(maxsize=1)
def source_card():
    card=Image.new("RGBA",(632,630))
    d=ImageDraw.Draw(card)
    d.rounded_rectangle((0,0,631,629),radius=20,fill="#edf0ed")
    d.ellipse((23,26,53,56),fill="#de4a34")
    text(d,(38,39),"r",23,"#ffffff","mm")
    text(d,(66,41),"r/spaceporn",26,"#21304a","lm")
    text(d,(608,40),"POST EXCERPT",20,"#53627b","rm","mono")
    for i,line in enumerate(wrap(POST,565,31)):
        text(d,(24,75+i*40),line,31,"#10192a")
    card.alpha_composite(sky_crop(584,375,(.5,.43)),(24,182))
    text(d,(25,568),"15 NOV 2026",22,"#465772",face="mono")
    text(d,(605,581),SOURCE_COUNT,23,"#ad3b34","rm")
    credit="Engraving by Adolf Vollmy" if HAS_REDDIT_ARTWORK else "Illustrative meteor reconstruction"
    text(d,(25,598),credit,19,"#465772","la","regular")
    return card


def arrow(d,a,b,color=LILAC,width=4):
    d.line((a,b),fill=color,width=width)
    length=hypot(b[0]-a[0],b[1]-a[1])
    if length:
        dx,dy=(b[0]-a[0])/length,(b[1]-a[1])/length
        d.polygon((b,(b[0]-dx*16+dy*8,b[1]-dy*16-dx*8),
                      (b[0]-dx*16-dy*8,b[1]-dy*16+dx*8)),fill=color)


def diamond(d,x,y,size,color):
    d.polygon(((x,y-size),(x+size,y),(x,y+size),(x-size,y)),fill=color)


def opening(im,t):
    d=ImageDraw.Draw(im)
    text(d,(47,148),"THE LEONIDS · 1833",21,TEAL,face="mono")
    text(d,(44,179),"The night the sky",48)
    text(d,(44,231),"looked like it fell",48)
    if t<2.45:
        im.alpha_composite(source_card(),(44,316-round(8*smooth(t/.55))))
    else:
        q=smooth((t-2.45)/1.45)
        w,h=632+round(20*q),650+round(127*q)
        im.alpha_composite(sky_crop(w,h,(.53,.38),zoom=1+q*.44),((W-w)//2,310-round(20*q)))
        tag(d,(51,973),"1833 LEONID STORM",GOLD)


def extract(im,t):
    d=ImageDraw.Draw(im)
    title(d,"PAUSE THE POST",["Pick one streak."],160)
    im.alpha_composite(sky_crop(630,514,(.57,.34),1.34),(45,293))
    d.rectangle((45,293,675,806),outline="#829ac7",width=4)
    d.rectangle((474,418,518,497),outline=GOLD,width=4)
    q=smooth((t-5.10)/1.30)
    center=point((498,459),(472,814),q)
    start=point((480,460),(430,701),q)
    end=point((504,499),(487,827),q)
    if 4.55<t<7.15:
        hand=(289,914+3*sin(t*4))
        bend=(337,842)
        d.line((hand,bend,center),fill="#315d62",width=8)
        d.line((hand,bend,center),fill=TEAL,width=3)
        diamond(d,*hand,8,TEAL)
    d.line((start,end),fill=GOLD,width=7)
    diamond(d,*center,11+round(22*smooth((t-6.4)/.7)),CREAM)
    if t>=6.4:
        d.rounded_rectangle((347,753,648,915),radius=17,fill="#151931",outline="#655580",width=3)
        gx,gy=467+7*sin(t*2),814+6*cos(t*2.7)
        diamond(d,gx,gy,41,GOLD)
        diamond(d,gx-15,gy-12,14,CREAM)
        text(d,(496,895),"COMET DUST",26,TEAL,"mm","mono")
    pixel(im,t,25,706,310)


def planet(d,x,y,size):
    d.ellipse((x-size-9,y-size-9,x+size+9,y+size+9),outline="#4866af",width=3)
    d.ellipse((x-size,y-size,x+size,y+size),fill="#336ddd",outline="#9fb9ff",width=3)
    d.polygon([(x+size*a,y+size*b) for a,b in [(-.73,-.34),(-.48,-.67),(-.23,-.47),(-.09,-.2),
        (-.40,-.01),(-.25,.27),(-.57,.43),(-.66,.19),(-.79,.06)]],fill="#79dca8")
    d.polygon([(x+size*a,y+size*b) for a,b in [(.06,-.62),(.57,-.49),(.72,-.27),(.48,.17),
        (.25,.24),(.39,.54),(.17,.79),(-.05,.46),(.02,.08),(-.07,-.25)]],fill="#54bd91")


def orbit(im,t,dense=False):
    d=ImageDraw.Draw(im)
    if dense:
        title(d,"NOVEMBER 1833",["A dense patch.","A meteor storm."],160)
    else:
        title(d,"1 · THE TRAIL",["Earth crosses","the comet’s trail."],160)
    d.rounded_rectangle((45,345,675,960),radius=25,fill="#151e3e",outline="#344670",width=2)
    x0,y0=82,586
    x1,y1=632,430
    d.line((x0,y0,x1,y1),fill="#41467c",width=4)
    for i,(p,s,r,z) in enumerate(dust[:190 if dense else 77]):
        x=x0+(x1-x0)*p
        y=y0+(y1-y0)*p+s*(65 if dense else 45)
        color=(LILAC,GOLD,CREAM,"#706ac3")[z]
        diamond(d,x,y,r if dense else r*.7,color)
    q=smooth((t-(23.1 if dense else 12.0))/(3.1 if dense else 5.1))
    pos=point((228,814),(434,416),q)
    arrow(d,(216,843),(445,386),"#518d99",3)
    if not dense:
        cx,cy=point((170,560),(600,438),smooth((t-12.1)/3.0))
        d.line((cx-94,cy+29,cx,cy),fill="#bdb1ff",width=12)
        diamond(d,cx,cy,22,CREAM)
        tag(d,(66,372),"TEMPEL-TUTTLE",LILAC)
        tag(d,(404,723),"DUST TRAIL",GOLD)
    else:
        tag(d,(353,681),"MORE GRAINS",GOLD)
    planet(d,*pos,52)
    text(d,(pos[0],pos[1]+72),"EARTH",21,TEAL,"mm","mono")
    pixel(im,t,35,840,169)


def atmosphere(im,t):
    d=ImageDraw.Draw(im)
    title(d,"2 · THE FLASH",["A grain hits","the atmosphere."],160)
    d.arc((-115,675,838,1300),185,350,fill="#507bec",width=29)
    d.ellipse((-112,693,835,1314),fill="#244a9d",outline="#84bbff",width=4)
    d.arc((-123,660,847,1281),181,354,fill="#78cfff",width=4)
    q=smooth((t-17.65)/3.2)
    p=point((167,408),(543,692),q)
    h=point((144,390),p,.66)
    d.line((h,p),fill=GOLD if t>=20.55 else "#8a8fbd",width=10 if t>=20.55 else 3)
    diamond(d,*p,18 if t>=20.55 else 9,CREAM)
    if t>=20.55:
        tag(d,(449,540),"METEOR",GOLD)
        arrow(d,(558,578),(540,660),GOLD)
    else:
        tag(d,(74,481),"DUST GRAIN",LILAC)
    text(d,(270,771),"EARTH’S ATMOSPHERE",24,"#cae8ff","mm","mono")
    pixel(im,t,31,826,200)


def ending(im,t):
    d=ImageDraw.Draw(im)
    im.alpha_composite(sky_crop(720,763,(.53,.45),1.04),(0,230))
    im.alpha_composite(Image.new("RGBA",(720,763),(10,19,41,91)),(0,230))
    d.rectangle((0,144,720,247),fill="#111b35")
    text(d,(46,161),"BACK UNDER THE 1833 SKY",22,GOLD,face="mono")
    text(d,(42,188),"A sky full of meteors.",49)
    for start,angle,speed,length,tint in shower:
        dist=((t-26.1+start)%1.51)*speed
        x=335+dist*cos(angle+1.56)
        y=302+dist*sin(angle+1.56)
        tail=(x-length*cos(angle+1.56),y-length*sin(angle+1.56))
        if 260<y<861:
            d.line((tail,(x,y)),fill=(CREAM,LILAC,GOLD)[tint],width=2+tint%2)
    pixel(im,t,29,724,312,"count")
    d.rounded_rectangle((362,838,660,972),radius=18,fill="#131932",outline=GOLD,width=3)
    text(d,(511,864),"METEOR COUNT",23,TEAL,"mm","mono")
    count="—" if t<29.07 else str(min(3,int((t-29.07)/.48)+1)) if t<30.85 else "…"
    text(d,(511,915),count,76,GOLD,"mm","mono")
    text(d,(663,1006),"Illustration + animation",17,PAPER,"ra","regular")


def render(t):
    im=space().copy()
    if t<4:
        opening(im,t)
    elif t<12:
        extract(im,t)
    elif t<17.46:
        orbit(im,t)
    elif t<23:
        atmosphere(im,t)
    elif t<26.15:
        orbit(im,t,True)
    else:
        ending(im,t)
    d=ImageDraw.Draw(im)
    brand(d)
    d.line((45,1182,675,1182),fill="#344263",width=2)
    text(d,(46,1206),"NASA SCIENCE",18,PAPER,face="mono")
    text(d,(671,1217),SOURCE_CREDIT,18,PAPER,"rm","regular")
    im.alpha_composite(captions(cue_at(t)))
    return im.convert("RGB")


def main():
    if "--check" in sys.argv:
        sheet=Image.new("RGB",(720,1280))
        for i,t in enumerate((.85,3.3,5.55,8.8,15.1,18.65,21.33,24.72,31.50)):
            sheet.paste(render(t).resize((240,426),R.LANCZOS),(i%3*240,i//3*426))
        sheet.save(ROOT/"Pilot contact sheet.jpg",quality=94)
        return
    start=perf_counter()
    src=ROOT/"Doctor Pixel Mix.wav"
    with wave.open(str(src),"rb") as a:
        data=np.frombuffer(a.readframes(a.getnframes()),dtype="<i2").reshape(-1,2)
    count=RATE//FPS
    assert len(data)==RATE*DURATION
    output=ROOT/"Doctor Pixel Explains - The 1833 Leonids.mp4"
    stage=ROOT/"pilot encoding.mp4"
    with av.open(str(stage),"w",options={"movflags":"+faststart"}) as f:
        f.metadata["title"]="Doctor Pixel Explains — The Night It Looked Like the Stars Were Falling"
        v=f.add_stream("libx264",rate=FPS)
        v.width,v.height,v.pix_fmt=W,H,"yuv420p"
        v.options={"crf":"17","preset":"fast"}
        a=f.add_stream("aac",rate=RATE)
        a.layout,a.bit_rate="stereo",160000
        for n in range(FPS*DURATION):
            frame=av.VideoFrame.from_ndarray(np.asarray(render(n/FPS)),format="rgb24")
            frame.pts,frame.time_base=n,Fraction(1,FPS)
            f.mux(v.encode(frame))
            af=av.AudioFrame.from_ndarray(np.ascontiguousarray(data[n*count:(n+1)*count].T),format="s16p",layout="stereo")
            af.pts,af.time_base,af.sample_rate=n*count,Fraction(1,RATE),RATE
            f.mux(a.encode(af))
        f.mux(v.encode())
        f.mux(a.encode())
    stage.replace(output)
    elapsed=perf_counter()-start
    with av.open(str(output)) as f:
        v=f.streams.video[0]
        assert (v.width,v.height,v.average_rate,v.duration*v.time_base)==(W,H,FPS,DURATION)
        assert sum(1 for _ in f.decode(video=0))==FPS*DURATION
    with av.open(str(output)) as f:
        assert sum(frame.samples for frame in f.decode(audio=0))>=RATE*DURATION
    render(31).save(ROOT/"Doctor Pixel Poster.png")
    report={"duration_seconds":DURATION,"dimensions":[W,H],"fps":FPS,"video_frames":FPS*DURATION,
            "caption_cues":len(CUES),"encode_seconds":round(elapsed,2),"file_bytes":output.stat().st_size,
            "opening_asset":"Locally supplied Reddit artwork" if HAS_REDDIT_ARTWORK else "Original procedural meteor illustration; Reddit artwork excluded"}
    (ROOT/"qa.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2),flush=True)


if __name__=="__main__":
    main()
