"""Tonmontage für Midas. Lokal mit Python 3, NumPy und FFmpeg."""
from pathlib import Path
import subprocess as sp
import numpy as np

ROOT = Path(__file__).resolve().parent
FS = 48000
T = 60
import json
def frames(t):
    return round(FS*t)
def db(value):
    return 10**(value/20)
def read(path, stereo=True, effect='anull'):
    n = 2 if stereo else 1
    data = sp.check_output(['ffmpeg','-v','error','-i',str(ROOT/path),'-vn','-af',effect,'-ar',str(FS),
                            '-ac',str(n),'-f','f32le','-'])
    return np.frombuffer(data,dtype='<f4').reshape(-1,n).copy()
def cut(x,a,b):
    return x[frames(a):frames(b)]
def put(target, clip, at, gain=0, left=.015, right=.04, pan=0):
    dest = target[frames(at):frames(at)+len(clip)]
    span = len(dest)
    env = np.full(span,db(gain),np.float32)
    for t,side in [(left,env),(right,env[::-1])]:
        n=min(frames(t),span)
        if n: side[:n] *= np.sin(np.linspace(0,np.pi/2,n))**2
    dest += np.reshape(clip[:span],(span,-1))*env[:,None]*np.sqrt([1-pan,1+pan])
def level(track, points):
    track *= np.interp(np.arange(len(track)),[frames(x) for x,y in points],[db(y) for x,y in points])[:,None]
def timebase(t):
    return np.arange(frames(t))/FS
def seconds(t):
    return np.zeros((frames(t),2),np.float32)


def score():
    music=read('ton/musik.mp3')[:frames(60)]
    # Wechsel von der Marktkomödie ins Goldwunder, Stille nach dem missglückten Festmahl.
    level(music,[(0,-9),(4.34,-10),(4.8,-5),(5.07,-12),(8.95,-12),(9.42,-9),
                 (10,-11),(11.5,-11),(12.3,-13),(13.2,-4),(17.96,-4),
                 (18.35,-12),(21.33,-12),(21.82,-4),(22.7,-5),(23.14,-12),
                 (25.96,-12),(26.42,-4),(27.1,-6),(27.6,-12),(30.0,-13),(30.5,-6),
                 (31.22,-14),(33.98,-14),(34.41,-6),(34.93,-14),(38.25,-14),
                 (38.83,-5),(39.52,-14),(43.17,-14),(43.9,-6),(48.56,-6),
                 (49.04,-15),(51.93,-14),(52.5,-6),(54.8,2),(56,7),(59.85,-5)])
    return music

def effects():
    fx=seconds(T)
    for i,begin,end,at,gain in [
      (1,.02,4.7,.02,6),(4,.55,2.7,13.43,-6),(5,1.66,3.8,19.66,10),
      (6,.02,2.35,23.02,9),(10,.03,2.84,39.03,8),(10,3.3,5.74,42.3,4),
      (11,.03,3.75,45.03,11),(13,.01,.95,54.01,6),(13,3.6,5.74,57.60,12)]:
        sound=read('szenen/%02d.mp4'%i)
        put(fx,cut(sound,begin,end),at,gain,.042,.18)
    # Das metallische Motiv kehrt bei jeder vergoldeten Berührung zurück.
    for sec,freq,gain in [(1.26,1318,-35),(12.47,987.77,-28),(14.43,1318,-23),
                           (20.88,987.77,-24),(24.5,659.3,-27),(43.47,1318,-31)]:
        t=timebase(1.63)
        for k,r in enumerate((1,2.004,2.697,3.06)):
            a=np.sin(2*np.pi*freq*r*t)*np.exp(-(3+k)*t)
            put(fx,a,sec,gain-5*k,.005,.28,.34 if k%2 else -.34)
    # Gewicht des Brotlaibs und ein sanfter Fluss unter dem Umschnitt
    t=timebase(.71)
    put(fx,np.sin(2*np.pi*(56*t+1.6*(1-np.exp(-65*t))))*np.exp(-8*t),21.28,-17,.003,.18)
    rng=np.random.default_rng(20261219)
    for pan in (-.87,.87):
        n=rng.normal(size=frames(11))
        n=np.convolve(n,np.ones(28)/28,mode='same')
        put(fx,n/np.std(n),38.05,-43,1.68,1.05,pan)
    return fx

def mix(out):
    voice=seconds(T)
    pos=0
    gains={1:-4,2:0,3:1.5,5:-3,6:-1,7:3.3,8:1,9:1.6,10:-3,12:2.4,13:-4.7}
    for r in json.loads((ROOT/'vidu.json').read_text()):
        i=r['part']
        if i in gains:
            voiceclip=read('sync/%02d.wav'%i,False,
                'highpass=f=78,acompressor=threshold=0.25:ratio=2:attack=7:release=100:makeup=1.14')
            if i==1:voiceclip=cut(voiceclip,0,4.67)
            put(voice,voiceclip,pos,gains[i],.005,.046)
            if i in (2,3,7,8,9,12):
                for delay,p in [(.041,-.38),(.093,.52)]:
                    put(voice,voiceclip,pos+delay,gains[i]-24,.005,.03,p)
        pos+=r['duration']
    total = voice+score()+effects()
    level(total,[(0,-9),(.14,0),(59,0),(59.96,-80)])
    sp.run(['ffmpeg','-y','-loglevel','error','-f','f32le','-ar',str(FS),'-ac','2','-i','-',
        '-af','alimiter=limit=0.835:attack=5:release=75:level=0:latency=1','-c:a','pcm_s24le',str(out)],
        input=total.astype('<f4').tobytes(),check=True)
if __name__=='__main__':
    import sys
    mix(Path(sys.argv[1]))
