"""Tonmontage für Ikarus. Lokal mit Python 3, NumPy und FFmpeg."""
from pathlib import Path
import subprocess as sp
import numpy as np

ROOT = Path(__file__).resolve().parent
FS = 48000
T = 74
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
    put(music,cut(src,32.20,43.48),25.72,-1,.52,.07)
    put(music,cut(src,46.13,47.02),37,-5,.01,.28)
    put(music,cut(src,47.79,60),61.3,0,.62,1.35)
    for base,key in [(0.24,0),(8.05,1),(69.3,2)]:
        notes=[(293.66,440,587.33,698.46),(146.83,220,293.66,440),(587.33,440,349.23,293.66)][key]
        for j,hz in enumerate(notes):
            put(music,lyre(hz),base+[0,.41,.81,1.62][j],-21 if key<2 else -25,.002,.2,-.26+j*.16)
    for x,f,t in [(3.38,698.46,1.10),(4.33,659.25,.78),(4.99,587.33,2.1),(8.5,440,1.3),(9.63,587.33,1.7)]:
        put(music,flute(f,t),x,-29,.12,.32,.40)
    level(music,[(0,-4),(.42,-8),(7.53,-8),(8.05,-2),(10.7,-2),(11.32,-8),(16.65,-8),(17.16,-2),
                 (19.3,-1),(20,-2),(21.72,-3),(22.10,-11),(26.53,-11),(27.1,-3),(33.03,-3),
                 (33.4,-12),(36.13,-11),(36.63,-3),(37,-2),(38,0),(61,0),(63,-5),(67.8,-6),(69,-5),(73.88,-19)])
    return music

def effects():
    fx=seconds(T)
    # Einzelne Originalgeräusche mit eigenen Blenden, keine Dialoge aus Vidu.
    pieces=[
      (1,.08,3.8,.01,-3),(1,4.2,7.74,4.23,7),
      (2,.04,2.61,8.04,21),
      (4,.77,4.68,17.77,-4),(6,.51,3.65,22.88,-11),
      (6,.02,5.08,27.02,-4),(6,3.06,5.24,34.4,-14),
      (8,.86,3.34,37.86,1),
      (15,.08,2.18,41.08,-1),(9,.18,2.86,42.84,-7),(9,4.19,5.65,45.55,-12),
      (10,.48,2.49,47.48,-9),(11,.28,2.52,49.12,-4),
      (11,.58,5.66,51.58,-5),(12,.09,2.71,57.09,-9),
      (16,.06,2.65,60.06,7),(14,.02,5.72,68.02,6)]
    sounds={}
    for i,begin,end,at,gain in pieces:
        if i not in sounds: sounds[i]=read('szenen/%02d.mp4'%i)
        put(fx,cut(sounds[i],begin,end),at,gain,.045,.12)
    # Tiefer Puls, Wind im Sturz und dumpfer Übergang ins Wasser
    t=timebase(10.8)
    drone=np.sin(2*np.pi*(36.71*t+1.6*(1-np.exp(-3.2*t))))+.50*np.sin(2*np.pi*73.42*t)+.17*np.sin(2*np.pi*110*t)
    put(fx,drone*(.52+.08*np.cos(t*2.7)+.33*np.exp(-t*3)),37,-19,.08,.56)
    for start,length,peak,decay,gain in [(37.04,1.8,78,2.75,-13),(43.25,2.5,104,2,-14),(47.73,2.56,68,1.7,-11)]:
        t=timebase(length)
        put(fx,np.sin(2*np.pi*(31*t+peak/9*(1-np.exp(-9*t))))*np.exp(-decay*t),start,gain,.01,.25)
    for at,duration,gain,attack,tail,depth in [(0,8.2,-37,1,1.45,260),(16.4,21.6,-37,.71,1,90),
                                               (41.0,6.74,-26,5,.22,80),(47.68,9.40,-34,1,1.4,620),
                                               (57,3.2,-38,.12,.43,190),(67.7,6.3,-40,1.47,.85,145)]:
        for pan in [-.84,.84]:
            n=rng.normal(size=frames(duration))
            n=np.convolve(n,np.ones(depth)/depth,mode='same')
            n=n-np.roll(n,310)
            put(fx,n/np.std(n),at,gain-3,attack,tail,pan)
    # Das letzte Wasserrauschen klingt hinter der Feder aus.
    put(fx,cut(sounds[14],.09,2.64),71.04,3,.6,.81,-.56)
    # Luftblasen und ein kurzes Schluckgeräusch unter Wasser.
    for sec in [48.84,49.3,49.73,50.77,51.04,51.2,52.07,52.7,53.35,54.44,55.73,56.04,56.33]:
        for j in range(3):
            t=timebase(.15)
            hz=rng.uniform(285,960)
            sound=np.sin(2*np.pi*hz*(t+2.6*t*t))*np.exp(-30*t)
            put(fx,sound,sec+j*rng.uniform(.025,.088),rng.uniform(-39,-30),.008,.024,rng.uniform(-.7,.7))
    t=timebase(.29)
    gulp=np.sin(2*np.pi*(183*t-223*t*t))+.24*np.sin(2*np.pi*(366*t-445*t*t))
    put(fx,gulp,55.39,-22,.05,.16)
    # Eine leise Erinnerung an die Werkstatt während Daidalos nach seinem Sohn sucht.
    for j,freq in enumerate((293.66,349.23,440,293.66)):
        put(fx,lyre(freq),57.17+.77*j,-25,.003,.6,-.17)
    return fx

def mix(out):
    voice=seconds(T)
    for name,start,vol,pan in [('01-kreta',.025,-3,0),('02-wachs',11.31,1.5,.075),('03-flug',22.09,3,-.05),
                              ('04-ruf',33.40,-1,0),('werkbank-trauer',63.18,1,0),('05-meer',68.12,-3,0)]:
        a=read('ton/'+name+'.wav',False,'highpass=f=78,acompressor=threshold=0.25:ratio=2:attack=7:release=100:makeup=1.14')
        if name=='01-kreta':a=cut(a,0,7.93)
        put(voice,a,start,vol,.006,.036,pan)
        # Die beiden Rufe im Freien bekommen ein sehr kurzes räumliches Echo.
        if name in ('03-flug','04-ruf'):
            for d,dbs,w in [(.094,-20,.53),(.181,-23,-.52),(.321,-27,.71),(.432,-31,-.62)]:
                put(voice,a,start+d,vol+dbs,.01,.08,w)
    total = voice+score()+effects()
    level(total,[(0,-11),(.16,0),(73,0),(73.96,-80)])
    sp.run(['ffmpeg','-y','-loglevel','error','-f','f32le','-ar',str(FS),'-ac','2','-i','-',
        '-af','alimiter=limit=0.835:attack=5:release=75:level=0:latency=1','-c:a','pcm_s24le',str(out)],
        input=total.astype('<f4').tobytes(),check=True)
if __name__=='__main__':
    import sys
    mix(Path(sys.argv[1]))
