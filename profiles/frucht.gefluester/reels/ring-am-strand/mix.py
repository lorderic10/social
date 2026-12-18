"""Synchronfassung mit eigener Musik und ausgewählten Geräuschen der Vidu-Clips."""
from pathlib import Path
import subprocess as sp
import wave
import numpy as np
from dialog import lines
here = Path(__file__).parent
sr=48000
rng=np.random.default_rng(92)

def read(name,af="anull",channels=1):
    raw=sp.check_output(["ffmpeg","-v","error","-nostdin","-i",str(here/name),"-vn","-af",af,"-ac",str(channels),"-ar",str(sr),"-f","f32le","-"])
    return np.frombuffer(raw,dtype="<f4").astype(float).reshape(-1,channels)
def amp(db):
    return 10**(db/20)
def rms(a):
    return np.sqrt(np.mean(a**2))
def put(mono,sec,db,pan=0,fade=.01):
    size=min(len(mono),len(mix)-int(sr*sec))
    if size<=0: return
    x=mono[:size].reshape(-1).copy()
    f=min(size//3,int(fade*sr))
    if f:
        x[:f]*=np.linspace(0,1,f)
        x[-f:]*=np.linspace(1,0,f)
    x*=amp(db)/max(.0001,rms(x))
    j=round(sec*sr)
    mix[j:j+size]+=x[:,None]*np.sqrt([1-pan,1+pan])
def fx(shot,start,end,db,offset=0):
    x=read(f"szenen/{shot:02d}.mp4")
    put(x[int(start*sr):int(end*sr)],(shot-1)%5*6+start+offset,db,fade=.045)
def chime(at,f,power,pan=0,dur=.55):
    t=np.arange(int(dur*sr))/sr
    x=(np.sin(2*np.pi*f*t)+.25*np.sin(2*np.pi*2.7*f*t))*np.exp(-5*t/dur)
    put(x,at,power,pan,.003)
def breath(at,dur,db,pan=0):
    t=np.linspace(0,1,int(dur*sr))
    hiss=rng.standard_normal(len(t))
    x=np.convolve(hiss,np.ones(13)/13,'same')-np.convolve(hiss,np.ones(80)/80,'same')
    put(x*np.sin(np.pi*t)**2,at,db,pan)
def voice(idx,at,pitch,speed,db=-17,pan=0):
    p=here/f"ton/{idx:02d}.wav"
    with wave.open(str(p)) as f: source=f.getframerate()
    af=f"asetrate={round(source*pitch)},aresample={sr},atempo={(speed/pitch)**0.5},atempo={(speed/pitch)**0.5},highpass=f=105,equalizer=f=2850:width_type=o:width=1.2:g=1.5,acompressor=threshold=0.16:ratio=2.8:attack=8:release=100"
    x=read(p,af).ravel()
    put(x,at,db,pan,.006)
    put(x,at+.054,db-24,-.34,.005)
    put(x,at+.084,db-26,.38,.005)
    print(f"{idx:02d} {at:.2f}–{at+len(x)/sr:.2f} {lines[idx][-1]}")

for part in (1,2):
    mix=read(f"musik/titel{part}.wav",channels=2)*.34
    # Subtle moving surf under the dialogue.
    for i in range(10):
        breath(i*3+.07,3.8,-41,.29*(-1)**i)
    for idx,(scene,start,role,emotion,length,pitch,line) in enumerate(lines):
        if (scene-1)//5!=part-1 or idx in (1,6,9,15): continue
        at=(scene-1)%5*6+start
        speed={0:.93,2:.97,3:.86,4:.82,5:.87,6:.86,7:.94,8:.87,9:.8,10:.94,12:.82,13:.83,14:.78,17:.93,18:.94,19:.92}.get(idx,1)
        if role=='Chor':
            for j,(delta,pit,pace,pan) in enumerate([(0,1.15,.66,0),(.04,1.46,.65,.60),(.095,1.31,.71,-.65),(.06,1.05,.68,.35),(.12,1.55,.65,-.45)]):
                voice(idx,at+delta,pit,pace,-24,pan)
        else:
            voice(idx,at,pitch,speed)
    if part==1:
        fx(1,.01,.74,-24)
        chime(.04,1480,-30,.2)
        chime(.21,1865,-31,-.2)
        fx(1,2.77,4.35,-21)
        fx(1,4.96,5.64,-29)
        fx(2,.03,.90,-18)
        for i in range(24):
            at=6+.176*i
            breath(at,.078,-32,.25*(-1)**i)
        fx(3,.01,.53,-25)
        fx(3,4.65,5.72,-25)
        chime(17.20,740,-33)
        chime(17.66,1108,-34)
        fx(4,.05,1.05,-17)
        fx(5,.72,1.59,-17)
        breath(20.64,.46,-30,.25)
        breath(24.14,.38,-28,-.35)
        fx(5,4.36,5.73,-25)
    else:
        fx(6,.28,.90,-29)
        fx(6,5.20,5.7,-26)
        breath(11.57,.62,-28,.24)
        fx(8,.01,1.9,-28)
        fx(8,2.22,3.65,-19)
        fx(9,3.73,5.72,-22)
        breath(21.04,.13,-23)
        fx(10,.02,.94,-26)
        fx(10,4.10,5.72,-23)
    mix*=amp(-20)/rms(mix)
    mix=np.tanh(mix*1.32)*.92
    mix[-3600:]*=np.linspace(1,0,3600)[:,None]
    with wave.open(str(here/f"ton/mix-{part}.wav"),"wb") as w:
        w.setparams((2,2,sr,0,"NONE","NONE"))
        w.writeframes((32767*mix).astype("<i2").tobytes())
