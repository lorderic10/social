"""Trockene Dialoge für die Bildsynchronisation und den Schnitt vorbereiten."""
import json
import os
from pathlib import Path
import numpy as np
import subprocess as sp
import wave
os.chdir(Path(__file__).resolve().parent)
FS=48000
# Versatz im jeweiligen Clip und Sprechtempo. Die Bildzeiten richten sich nach diesem Ton.
TAKES={1:(.09,1),2:(.04,.95),3:(.03,.89),5:(.45,.95),6:(.18,1),7:(.62,.92),
       8:(.43,.93),9:(.05,.99),10:(.73,1),12:(.08,.90),13:(.44,.965)}
def record():
    timings={}
    scenes=json.loads(Path('vidu.json').read_text())
    for name,role,voice,line in json.loads(Path('dialog.json').read_text()):
        nr=int(name[:2])
        start,tempo=TAKES[nr]
        if 'midas' in name:name+='-w'
        track=Path('ton')/name
        t=json.loads(track.with_suffix('.json').read_text())
        txt=''.join(t['characters'])
        words=[[txt[i:].split()[0],round(start+sec/tempo,3)] for i,sec in enumerate(t['character_start_times_seconds']) if i>0 and txt[i-1]==' ']
        tone=sp.check_output(['ffmpeg','-v','error','-i',str(track.with_suffix('.mp3')),'-ac','1','-ar',str(FS),
            '-af','atempo='+str(tempo),'-f','f32le','-'])
        raw=np.frombuffer(tone,'<f4').copy()
        pad=np.zeros(scenes[nr-1]['duration']*FS,dtype='<f4')
        stop=np.flatnonzero(abs(raw)>.006)[-1]+1
        raw=raw[:min(stop+int(FS*.085),len(pad)-round(start*FS))]
        assert len(raw)>=stop,name
        raw[:144]*=np.linspace(0,1,144)
        raw[-480:]*=np.linspace(1,0,480)
        begin=round(start*FS)
        assert begin+len(raw)<=len(pad),name
        pad[begin:begin+len(raw)]=raw
        with wave.open(f'sync/{nr:02}.wav','wb') as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(FS)
            f.writeframes(np.round(np.clip(pad,-1,.99994)*32767).astype('<i2').tobytes())
        timings[nr]=dict(name=name,offset=start,tempo=tempo,words=words,stop=round((len(raw)+begin)/FS,3))
        print(nr,' '.join(str(w)+str(s) for w,s in words),timings[nr]['stop'])
    Path('sprechzeiten.json').write_text(json.dumps(timings,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':record()
