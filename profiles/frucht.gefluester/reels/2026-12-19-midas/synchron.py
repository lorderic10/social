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
    # Wunsch. Vallah, Bruder / alles / anfasse / soll zu Gold werden
    2:[(0,0),(.25,4),(.42,8),(.55,10),(.72,13),(.91,18),(1.2,22),(1.38,27),
       (1.55,33),(1.76,37),(1.96,41),(2.12,44),(2.33,51),(2.46,55),(2.60,61),
       (2.79,68),(2.94,71),(3.10,73),(3.22,76),(3.35,79),(3.55,84),(3.76,88),
       (4.11,95),(4.5,105),(5,120)],
    # Dionysos gewährt die Gabe. Rundung bei Wunsch
    3:[(0,0),(.2,5),(.42,11),(.60,19),(.73,23),(.86,29),(.99,33),(1.10,36),
       (1.24,41),(1.44,47),(1.62,54),(1.78,60),(2.01,65),(2.19,68),(3,72)],
    # Wie soll ich das essen?
    7:[(0,0),(.52,9),(.84,18),(.99,23),(1.14,30),(1.24,33),(1.39,37),(1.52,42),
       (1.68,49),(1.82,53),(2.01,60),(2.14,64),(2.34,67),(2.49,73),
       (2.62,78),(2.72,81),(2.89,87),(3.11,91),(4,96)],
    # Bitte um Erlösung. Mundverschluss vor bitte und nach nimm
    8:[(0,1),(.48,13),(.71,19),(.88,24),(1.01,29),(1.08,34),(1.16,40),
       (1.33,46),(1.49,53),(1.61,61),(1.73,66),(1.94,70),(2.22,76),
       (2.38,80),(2.54,84),(2.73,90),(2.91,93),(4,96)],
    # Weisung am Fluss. Akzent auf Paktolos
    9:[(0,0),(.20,6),(.37,13),(.54,18),(.71,23),(.91,28),(1.22,33),
       (1.42,39),(1.57,43),(1.76,47),(1.94,52),(2.06,56),(2.22,58),
       (2.43,60),(2.56,62),(2.70,66),(2.8,69),(2.97,74),(3.13,81),(3.30,85),(4,96)],
    # Zurück beim Brot. Pause vor der Bitte und geschlossener Mund vor Brot
    12:[(0,0),(.34,4),(.53,8),(.67,11),(.82,17),(.97,29),(1.09,39),
        (1.22,43),(1.35,47),(1.53,51),(1.69,55),(1.86,60),(2.03,65),
        (2.15,69),(2.28,74),(2.47,78),(2.66,83),(2.90,88),(3.67,98),(5,120)]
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
    for nr in BEATS:
        sync(nr,BEATS[nr])
