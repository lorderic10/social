"""Mundbewegungen der vier sprechenden Vidu-Figuren an den fertigen Stimmen ausrichten.
Die Paare geben die Zielzeit in Sekunden und das passende Originalbild bei 24 fps an.
Die Zwischenbilder entstehen per bidirektionalem optischem Fluss aus benachbarten Videobildern.
"""
from pathlib import Path
import cv2
import numpy as np
import subprocess as sp
import os

os.chdir(Path(__file__).resolve().parent)
FPS=24
# Die Marken stammen aus der Sichtung von Mundöffnung, Lippenverschluss und Rundung.
BEATS={
    # Flieg / nicht zu nah / an die Sonne / mein Sohn / Digga Bro Alter ey / sonst schmilzt das Wachs
    3:[(0,0),(.30,2),(.46,5),(.64,10),(.82,16),(1.04,23),(1.27,29),(1.43,36),
       (1.60,41),(1.82,44),(1.97,49),(2.14,55),(2.34,63),(2.41,66),
       (2.51,70),(2.60,76),(2.67,80),(2.80,85),(2.99,89),(3.18,93),(3.31,97),
       (3.53,104),(3.73,106),(3.88,109),(4.08,113),(4.23,119),(4.41,124),
       (4.62,130),(4.74,132),(4.91,136),(5.16,139),(6,144)],
    # Lachen / Wir / flie-gen / wirk-lich / Dig-ga / Lippenverschluss B / ro / Al-ter / ey
    5:[(0,0),(.43,12),(.85,27),(1.16,36),(1.32,41),(1.50,45),(1.72,49),(1.79,52),
       (1.94,55),(2.14,58),(2.32,60),(2.50,65),(2.73,70),(2.98,76),(3.12,78),
       (3.24,80),(3.34,84),(3.43,89),(3.59,94),(3.68,98),(3.81,100),(4.06,105),
       (4.21,108),(4.36,112),(5,120)],
    # Ikarus / Digga / Bro / Alter / ey / nicht / höher
    7:[(0,0),(.48,4),(.63,6),(.78,8),(.96,12),(1.16,16),(1.27,19),
       (1.36,22),(1.49,28),(1.63,32),(1.72,35),(1.84,39),(1.99,45),
       (2.12,50),(2.27,57),(2.36,62),(2.48,68),(2.65,72),(2.97,78),
       (3.33,83),(3.52,88),(4,96)],
    # Ich hab ihm doch gesagt / Pause / Digga / Bro / Alter / ey / Atem und Blick nach unten
    13:[(0,0),(.30,1),(.41,4),(.52,8),(.61,14),(.71,16),(.88,20),(1.06,24),
        (1.35,29),(1.54,34),(1.74,39),(2.06,45),(2.18,48),(2.28,52),
        (2.37,58),(2.42,63),(2.57,69),(2.69,76),(2.77,82),(2.99,90),
        (3.13,94),(3.24,98),(3.52,101),(4.25,110),(5,120)]
}

def sync(nr,anchors):
    cv2.setNumThreads(3)
    src=Path('szenen')/f'{nr:02}.mp4'
    audio=Path('sync')/f'{nr:02}.wav'
    dst=audio.with_suffix('.mp4')
    width,height=528,960
    xy=np.stack(np.meshgrid(np.arange(width),np.arange(height)),axis=-1).astype('float32')
    data=sp.check_output(['ffmpeg','-v','error','-i',str(src),'-an','-f','rawvideo','-pix_fmt','bgr24','-'])
    images=np.frombuffer(data,np.uint8).reshape((-1,height,width,3))
    times,frames=np.array(anchors).T
    assert min(np.diff(times))>0 and min(np.diff(frames))>0
    mapping=np.interp(np.arange(round(times[-1]*FPS))/FPS,times,frames)
    flow=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    def remap(img,vec,fraction):
        return cv2.remap(img,xy-vec*fraction,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','528x960','-r','24','-i','-',
        '-i',str(audio),'-c:v','libx264','-preset','veryfast','-threads','5','-crf','12','-pix_fmt','yuv420p',
        '-c:a','aac','-b:a','160k','-movflags','+faststart',str(dst)]
    previous=-1
    with sp.Popen(cmd,stdin=sp.PIPE) as encoder:
        for position in mapping:
            lower=int(position)
            frac=float(position-lower)
            if frac<.075 or frac>.925:
                out=images[round(position)]
            else:
                if lower!=previous:
                    a,b=images[lower:lower+2]
                    grey1,grey2=[cv2.cvtColor(x,cv2.COLOR_BGR2GRAY) for x in (a,b)]
                    fw=flow.calc(grey1,grey2,None)
                    bw=flow.calc(grey2,grey1,None)
                    previous=lower
                out=cv2.addWeighted(remap(a,fw,frac),1-frac,remap(b,bw,1-frac),frac,0)
            encoder.stdin.write(out.tobytes())
        encoder.stdin.close()
        if encoder.wait():raise RuntimeError('FFmpeg')
    print(nr,len(mapping),'Bilder',flush=True)
if __name__=='__main__':
    for nr in (5,3,7,13):
        sync(nr,BEATS[nr])
