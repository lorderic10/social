"""Tonmontage für Ikarus. Lokal mit Python 3, NumPy und FFmpeg."""
from pathlib import Path
import subprocess as sp
import numpy as np

ROOT = Path(__file__).resolve().parent
FS = 48000
T = 60
rng = np.random.default_rng(18012)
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

# Leise Lyra und Flöte in d-Moll für die Küste. Die absteigende Figur kehrt am Ende wieder.
def lyre(f):
    t = timebase(2.2)
    s = np.zeros_like(t)
    for k in range(1,10):
        s += np.sin(2*np.pi*f*k*(1+0.00015*k*k)*t)*np.exp(-(2.5+.95*k)*t)/k**.95
    return s*(1-np.exp(-420*t))
def flute(f,length):
    t=timebase(length)
    p=2*np.pi*f*t-.16*np.cos(2*np.pi*5*t)
    return (np.sin(p)+.10*np.sin(2*p)+.09*np.sin(3*p)+.016*rng.normal(size=len(t)))*(1-np.exp(-t*18))
def score():
    src=read('ton/musik.mp3')
    music=seconds(T)
    # Der erste große Schlag trifft den Absprung bei 19,4 s.
    put(music,cut(src,0,26.24),0,-1,.52,.52)
    put(music,cut(src,32.20,44.48),25.72,-1,.52,.07)
    put(music,cut(src,46.13,47.02),38,-5,.01,.28)
    put(music,cut(src,47.79,60),50.2,0,.62,1.35)
    for base,key in [(0.24,0),(8.05,1),(54.6,2)]:
        notes=[(293.66,440,587.33,698.46),(146.83,220,293.66,440),(587.33,440,349.23,293.66)][key]
        for j,hz in enumerate(notes):
            put(music,lyre(hz),base+[0,.41,.81,1.62][j],-21 if key<2 else -25,.002,.2,-.26+j*.16)
    for x,f,t in [(3.38,698.46,1.10),(4.33,659.25,.78),(4.99,587.33,2.1),(8.5,440,1.3),(9.63,587.33,1.7)]:
        put(music,flute(f,t),x,-29,.12,.32,.40)
    level(music,[(0,-4),(.42,-8),(7.53,-8),(8.05,-2),(10.7,-2),(11.32,-8),(16.65,-8),(17.16,-2),
                 (19.3,-1),(20,-2),(21.72,-3),(22.10,-11),(26.53,-11),(27.1,-3),(33.55,-3),
                 (34,-11),(36.97,-11),(37.49,-2),(38,-1),(39,0),(51.8,0),(52.5,-5),(58.6,-5),(59.8,-19)])
    return music

def effects():
    fx=seconds(T)
    # Einzelne Originalgeräusche mit eigenen Blenden, keine Dialoge aus Vidu.
    pieces=[
      (1,.23,4.43,.01,-5),(1,4.2,7.74,4.23,12),
      (2,.04,4.52,8.04,21),(2,4.82,7.48,12.82,8),
      (3,1.03,2.84,18.16,-4),(4,.15,4.73,22.15,-3),
      (5,.02,3.8,27.02,-4),(6,.16,3.79,33.16,4),
      (7,.06,2.27,38.06,8),(7,2.34,4.74,40.34,1),
      (8,.30,4.1,43.3,-7),(8,4.06,5.74,47.06,-6),
      (9,.46,2.47,49.51,-7),(9,2.52,6.45,51.52,-10),
      (10,.02,3.73,56.02,19)]
    sounds={}
    for i,begin,end,at,gain in pieces:
        if i not in sounds: sounds[i]=read('szenen/%02d.mp4'%i)
        put(fx,cut(sounds[i],begin,end),at,gain,.045,.12)
    # Tiefer Puls, Wind im Sturz und dumpfer Übergang ins Wasser
    t=timebase(11.9)
    drone=np.sin(2*np.pi*(36.71*t+1.6*(1-np.exp(-3.2*t))))+.50*np.sin(2*np.pi*73.42*t)+.17*np.sin(2*np.pi*110*t)
    put(fx,drone*(.52+.08*np.cos(t*2.7)+.33*np.exp(-t*3)),38,-19,.08,.56)
    for start,length,peak,decay,gain in [(38.04,1.8,78,2.75,-13),(44.55,2.5,104,2,-14),(49.68,2.56,68,1.7,-11)]:
        t=timebase(length)
        put(fx,np.sin(2*np.pi*(31*t+peak/9*(1-np.exp(-9*t))))*np.exp(-decay*t),start,gain,.01,.25)
    for at,duration,gain,attack,tail,depth in [(0,8.2,-37,1,1.45,260),(16.4,21.6,-37,.71,1,90),
                                               (42.5,7.24,-26,5,.22,80),(49.75,4.1,-34,1,1.4,620),
                                               (54.1,5.9,-41,2.3,.99,145)]:
        for pan in [-.84,.84]:
            n=rng.normal(size=frames(duration))
            n=np.convolve(n,np.ones(depth)/depth,mode='same')
            n=n-np.roll(n,310)
            put(fx,n/np.std(n),at,gain-3,attack,tail,pan)
    # Das letzte Wasserrauschen klingt hinter der Feder aus.
    put(fx,cut(sounds[10],.09,2.64),57.31,7,.6,.81,-.56)
    return fx

def mix(out):
    voice=seconds(T)
    for name,start,vol,pan in [('01-kreta',.025,-3,0),('02-wachs',11.34,1.5,.075),('03-flug',22,3,-.05),
                              ('04-ruf',33.96,-1,0),('05-meer',52.63,-3,0)]:
        a=read('ton/'+name+'.mp3',False,'highpass=f=78,acompressor=threshold=0.25:ratio=2:attack=7:release=100:makeup=1.14')
        if name=='01-kreta':a=cut(a,0,7.93)
        put(voice,a,start,vol,.006,.036,pan)
        # Die beiden Rufe im Freien bekommen ein sehr kurzes räumliches Echo.
        if name in ('03-flug','04-ruf'):
            for d,dbs,w in [(.094,-20,.53),(.181,-23,-.52),(.321,-27,.71),(.432,-31,-.62)]:
                put(voice,a,start+d,vol+dbs,.01,.08,w)
    total = voice+score()+effects()
    level(total,[(0,-11),(.16,0),(59,0),(59.96,-80)])
    sp.run(['ffmpeg','-y','-loglevel','error','-f','f32le','-ar',str(FS),'-ac','2','-i','-',
        '-af','alimiter=limit=0.835:attack=5:release=75:level=0:latency=1','-c:a','pcm_s24le',str(out)],
        input=total.astype('<f4').tobytes(),check=True)
if __name__=='__main__':
    import sys
    mix(Path(sys.argv[1]))
