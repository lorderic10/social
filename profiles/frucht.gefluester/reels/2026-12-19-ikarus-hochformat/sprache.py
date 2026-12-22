"""Nur die vier Worte im Einschub beschleunigen. Anfang und Ende bleiben in Originaltonhöhe."""
import json
from pathlib import Path
import numpy as np
import subprocess as sp
import wave
import os

os.chdir(Path(__file__).resolve().parent)
FS=48000
# Inklusive Anlaut und Ausklang anhand der ElevenLabs-Marken und der Tonspur.
BORDERS=[(4.568,6.040),(2.080,3.795),(3.034,5.000),(.838,2.382),(1.670,3.136),(1.970,3.720)]
# Startpunkte für den trockenen Dialog innerhalb der portraitfüllenden Einstellung.
SHOTS={3:(2,.31,6),5:(3,.09,5),7:(4,.40,4),13:(6,.18,5)}
def write(path,a):
    with wave.open(str(path),'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(FS)
        f.writeframes(np.round(np.clip(a,-1,.99994)*32767).astype('<i2').tobytes())
def speech():
    result={}
    words=[]
    for idx, p in enumerate(sorted(Path('ton').glob('0*.json')),1):
        if idx==6: p=Path('ton/werkbank-trauer.json')
        a,b=[round(x*FS) for x in BORDERS[idx-1]]
        x=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',str(p.with_suffix('.mp3')),'-ac','1','-ar',str(FS),'-f','f32le','-']),'<f4')
        b=min(b,len(x))
        pad=1200
        speed=1.5
        raw=np.pad(x,(pad,pad*6))
        mid=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-f','f32le','-ar',str(FS),'-ac','1','-i','-',
            '-af','atempo=1.5','-f','f32le','-'],input=raw[a-pad//2:b+5*pad].tobytes()),'<f4')
        length=round((b-a)/speed)
        overlap=round(FS*.008)
        src=mid[pad-overlap:pad+length+overlap].copy()
        fade=np.sin(np.linspace(0,np.pi/2,2*overlap))**2
        src[:2*overlap]=src[:2*overlap]*fade+raw[pad+a-overlap:pad+a+overlap]*(1-fade)
        src[-2*overlap:]=src[-2*overlap:]*(1-fade)+raw[pad+b-overlap:pad+b+overlap]*fade
        y=np.concatenate([x[:a-overlap],src,x[b+overlap:]])
        y[:200]*=np.linspace(0,1,200)
        y[-440:]*=np.linspace(1,0,440)
        result[idx]=y
        write(Path('ton')/(p.stem+'.wav'),y)
        d=json.loads(p.read_text())
        txt=''.join(d['characters'])
        assert txt.count('Digga Bro Alter ey')==1
        def at(t):
            t*=FS
            return round((min(t,a)+(min(max(t,a),b)-a)/speed+max(0,t-b))/FS,4)
        words.append(dict(datei=p.stem,tempo=speed,beginn=a/FS,ende_original=b/FS,ende_final=(a+length)/FS,
                          woerter=[[txt[i:].split()[0],at(t)] for i,t in enumerate(d['character_start_times_seconds']) if i>0 and txt[i-1]==' ']))
    Path('sprechzeiten.json').write_text(json.dumps(words,ensure_ascii=False,indent=2)+'\n')
    for nr,(idx,offset,duration) in SHOTS.items():
        out=np.zeros(duration*FS,dtype='<f4')
        speech=result[idx]
        start=round(offset*FS)
        out[start:start+len(speech)]=speech
        write(Path('sync')/f'{nr:02}.wav',out)
if __name__=='__main__': speech()
