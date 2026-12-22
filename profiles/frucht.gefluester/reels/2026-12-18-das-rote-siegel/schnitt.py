"""Lokaler Schnitt für Das rote Siegel. Benötigt FFmpeg, libass, Cabin und NumPy."""
import numpy as np
from pathlib import Path
import math, os, subprocess as sp, tempfile, wave

os.chdir(Path(__file__).resolve().parent)
FS=48000
T=6
def ff(*params):
    sp.run(['ffmpeg','-hide_banner','-loglevel','error','-y',*map(str,params)],check=True)
def read(file):
    b=sp.check_output(['ffmpeg','-v','error','-i',file,'-vn','-ar',str(FS),'-ac','1','-f','f32le','-'])
    return np.frombuffer(b,dtype='<f4').astype(float)
def clip(a,start,end):
    return a[round(start*FS):round(end*FS)]
def smooth(x,ms=12):
    a=x.copy()
    n=min(len(a)//2,round(FS*ms/1000))
    if n:
        ramp=np.sin(np.linspace(0,np.pi/2,n))**2
        a[:n]*=ramp
        a[-n:]*=ramp[::-1]
    return a
def put(track,x,at,gain=1.,pan=0):
    first=round(at*FS)
    segment=track[first:first+len(x)]
    segment+=x[:len(segment),None]*gain*np.sqrt([1.-pan,1.+pan])
def tone(hz,secs,decay=5.,bright=.22):
    t=np.arange(round(FS*secs))/FS
    t0=t*2*math.pi*hz
    env=(1.-np.exp(-t*160))*np.exp(-t*decay)
    return smooth(env*(np.sin(t0)+bright*np.sin(2.005*t0)+.07*np.sin(3*t0)+.04*np.sin(4.012*t0)),5)
def impact(hz,length):
    t=np.arange(round(length*FS))/FS
    return smooth(np.sin(2*np.pi*hz*(t+.012*(1-np.exp(-65*t))))*np.exp(-t*16),4)
def noise(rng, time,soft=7):
    n=rng.normal(size=round(time*FS))
    n=np.convolve(n,np.ones(soft)/soft,'same')
    return n/np.std(n)
def foley(track,rng,at,duration,amp,mode):
    t=np.arange(round(duration*FS))/FS
    y=noise(rng,duration,12 if mode=='paper' else 36)
    y=(y-np.roll(y,8 if mode=='paper' else 29))
    env=np.sin(t*math.pi/duration)**2
    if mode=='paper':
        env*=.6+.2*np.sin(t*71)+.2*np.sin(t*117)
    put(track,smooth(y*env),at,amp)
def speech(track,file,at,level,pan,shorten=False):
    a=read(file)
    if shorten:
        # Keep the original voice, remove only the middle of the long pause.
        a=np.r_[smooth(clip(a,0,.904),5),smooth(clip(a,1.31,1.96),5)]
        b=sp.check_output(['ffmpeg','-v','error','-f','f32le','-ar',str(FS),'-ac','1',
           '-i','-','-af','atempo=1.09','-f','f32le','-'],input=a.astype('<f4').tobytes())
        a=np.frombuffer(b,dtype='<f4').copy()
    a=smooth(a,5)
    active=a[np.abs(a)>.004]
    vol=level/np.sqrt(np.mean(active**2))
    put(track,a,at,vol,pan)
    # Very short reflections keep the two voices in the same kitchen.
    for delay,atten,side in [(.023,.055,.4),(.034,.043,-.45),(.059,.021,.3)]:
        put(track,a,at+delay,vol*atten,side)
def pcm(path,track):
    with wave.open(str(path),'wb') as f:
        f.setparams((2,2,FS,0,'NONE',''))
        f.writeframes((track.clip(-1,1)*32765).astype('<i2').tobytes())
def audio(part,path):
    track=np.zeros((T*FS,2))
    rng=np.random.default_rng(20261218+part)
    put(track,smooth(noise(rng,6,40),100),0,.00115)
    src=read(f'vidu-{part}.mp4')
    if part==1:
        # Vidu's tap, camera rush and paper rustle. Never mix the source dialogue.
        put(track,smooth(clip(src,0,1.50),20),0,.81)
        put(track,smooth(clip(src,3.8,4.40),20),3.80,.95)
        put(track,impact(115,.28),.365,.082)
        foley(track,rng,4.06,.40,.015,'paper')
        speech(track,'01-ella.mp3',1.64,.125,-.07)
        speech(track,'02-bruno.mp3',4.60,.122,.07)
        notes=[(.03,146.83,.060),(.38,440,.048),(.62,466.16,.037),(.96,220,.045),(1.21,293.66,.038),
               (1.45,349.23,.035),(3.69,130.81,.062),(3.81,329.63,.036),(3.93,392,.030),
               (4.34,220,.024),(5.49,277.18,.032),(5.63,659.26,.023)]
    else:
        foley(track,rng,.47,.54,.018,'swish')
        put(track,impact(230,.13),.94,.035)
        put(track,smooth(clip(src,0,.54),20),2.205,.74)
        foley(track,rng,3.35,.27,.012,'swish')
        put(track,impact(138,.19),3.89,.067)
        foley(track,rng,4.72,.49,.022,'paper')
        speech(track,'03-bruno.mp3',2.93,.121,.07)
        speech(track,'04-ella.mp3',4.22,.119,-.07,True)
        notes=[(.06,146.83,.055),(.15,440,.035),(.34,466.16,.032),
               (.95,587.33,.047),(1.07,880,.026),(1.27,1174.66,.016),
               (1.53,196,.043),(1.75,293.66,.031),(2.19,392,.025),(2.44,246.94,.021),
               (3.98,174.61,.043),(4.13,349.23,.023),(4.58,440,.020),(5.27,523.25,.025),
               (5.50,261.63,.032),(5.56,659.26,.023),(5.66,783.99,.018)]
    for j,(at,hz,level) in enumerate(notes):
        sound=tone(hz,1.17,4.2 if hz>280 else 3.5)
        put(track,sound,at,level,.31*(-1)**j)
        put(track,sound,at+.077,level*.18,-.44*(-1)**j)
    track=smooth(track.T[0],14)[:,None]*[1,0]+smooth(track.T[1],14)[:,None]*[0,1]
    track[-6000:]*=np.linspace(1.,0.,6000)[:,None]
    pcm(path,track)
def clock(t):
    cs=round(t*100)
    return f'0:00:{cs//100:02d}.{cs%100:02d}'
def titles(part,individual):
    s="""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Line,Cabin,88,&H00FCFFFF,&H00FFFFFF,&H001B1020,&H80211819,-1,0,0,0,100,100,0,0,1,6,3,5,50,50,0,1
Style: Moment,Cabin,57,&H00FAFFFF,&H00FFFFFF,&H66120715,&H80140810,-1,0,0,0,100,100,1,0,3,10,0,5,0,0,0,1
Style: Part,Cabin,42,&H00EBFFFF,&H00FFFFFF,&H591A0B1C,&H80140810,-1,0,0,0,100,100,3,0,3,10,0,5,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def add(a,b,sty,x,y,t):
        nonlocal s
        s+=f'Dialogue: 0,{clock(a)},{clock(b)},{sty},,0,0,0,,{{\\pos({x},{y})\\fad(51,72)}}{t}\n'
    if individual:
        add(0,1.55 if part==1 else .83,'Part',198,157,'TEIL '+str(part)+' / 2')
    if part==1:
        add(1.58,3.69,'Line',524,1330,r'Du hast meinen\N{\c&H0067D9FF&}Brief geöffnet!')
        add(4.38,5.86,'Line',524,1364,r'Schau mal {\c&H0067D9FF&}genauer.')
    else:
        add(1.0,2.185,'Moment',532,332,'Gestern · 18:07')
        add(2.72,4.06,'Line',522,1100,r'Die war {\c&H0067D9FF&}schon da.')
        add(4.16,5.94,'Line',522,1398,r'Tut mir leid, {\c&H0067D9FF&}Bruno.')
    return s
def prepare(d,part):
    wav=d/f'mix-{part}.wav'
    audio(part,wav)
    filters=('[0:v]trim=start_frame=0:end_frame=144,setpts=PTS-STARTPTS[raw]' if part==1 else
        '[0:v]split=3[a][b][c];[a]trim=start_frame=44:end_frame=97,setpts=PTS-STARTPTS[photo];'
        '[b]trim=start_frame=0:end_frame=44,setpts=PTS-STARTPTS[bruno];'
        '[c]trim=start_frame=97:end_frame=144,setpts=PTS-STARTPTS[ella];'
        '[photo][bruno][ella]concat=n=3:v=1:a=0,setpts=N/(24*TB)[raw]')
    filters+=';[raw]scale=1080:1964:flags=lanczos,crop=1080:1920:0:22,setsar=1,format=yuv420p[v]'
    ff('-i',f'vidu-{part}.mp4','-i',wav,'-filter_complex',filters,'-map','[v]','-map','1:a',
       '-af','volume=1.28,alimiter=limit=0.885:level=0:latency=1,apad,atrim=duration=6',
       '-r','24','-c:v','libx264','-preset','veryfast','-crf','12','-c:a','pcm_s16le',d/f'{part}.mkv')
    for kind in ['solo','gesamt']:
        (d/f'{part}-{kind}.ass').write_text(titles(part,kind=='solo'),encoding='utf-8')
def encode(d,parts,file,sub):
    inputs=[]
    vf=[]
    for i,part in enumerate(parts):
        inputs+=['-i',d/f'{part}.mkv']
        vf.append(f'[{i}:v]ass={d}/{part}-{sub}.ass,setpts=N/(24*TB)[v{i}];[{i}:a]asetpts=N/SR/TB[a{i}]')
    vf.append(''.join(f'[v{i}][a{i}]' for i in range(len(parts)))+f'concat=n={len(parts)}:v=1:a=1[v][a]')
    ff(*inputs,'-filter_complex',';'.join(vf),'-map','[v]','-map','[a]','-c:v','libx264','-preset','fast',
       '-crf','16','-threads','6','-pix_fmt','yuv420p','-r','24','-c:a','aac','-b:a','192k','-ar','48000',
       '-metadata','title=Das rote Siegel · Fruchtgeflüster','-metadata','comment=KI-generierter Kurzfilm · Vidu und ElevenLabs',
       '-movflags','+faststart',file)
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='siegel-') as tmp:
        d=Path(tmp)
        for part in (1,2):
            prepare(d,part)
            encode(d,[part],f'teil-{part}.mp4','solo')
        encode(d,[1,2],'das-rote-siegel.mp4','gesamt')

