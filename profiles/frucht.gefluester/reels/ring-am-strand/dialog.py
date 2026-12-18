"""Deutsche Synchronfassung. Argument ist der Pfad zu dem lokalen Piper-Modell."""
import sys
import wave
from pathlib import Path
import numpy as np

# Szene, Einsatz, Rolle, Emotion, Sprechtempo, Höhe, Text
lines = [
    (1,.82,'Bruno',0,.91,.98,'Stella, willst du mich heiraten?'),
    (2,.24,'Stella',0,.99,1.08,'Hey!'),
    (2,1.26,'Stella',1,1.04,1.42,'Bleib sofort stehen!'),
    (2,3.06,'Stella',1,1.04,1.42,'Gib mir meinen Ring zurück!'),
    (3,.89,'Krabbe',6,1.04,1.32,'Deinen?'),
    (3,2.14,'Krabbe',0,1.00,1.32,'Dann frag mal die Braut da drüben!'),
    (4,.35,'Paula',0,1.12,.96,'Bruno!'),
    (4,1.49,'Paula',6,1.04,1.21,'Wo bleibst du denn?'),
    (4,3.09,'Paula',1,1.04,1.21,'Wir heiraten in fünf Minuten!'),
    (5,.87,'Stella',0,1.11,1.10,'Bruno?'),
    (5,2.01,'Stella',1,1.04,1.42,'Du wolltest doch gerade mich heiraten!'),
    (6,.67,'Paula',6,1.04,1.21,'Moment mal!'),
    (6,2.08,'Paula',6,1.04,1.21,'Du hast uns beiden einen Antrag gemacht?'),
    (7,.18,'Krabbe',6,1.06,1.32,'Euch beiden?'),
    (7,2.32,'Krabbe',0,1.03,1.32,'Mädels, dreht euch mal um!'),
    (8,2.48,'Chor',0,1.15,1.00,'Bruno!'),
    (8,3.93,'Chor',1,1.04,1.21,'Wir warten!'),
    (9,.62,'Stella',0,1.04,1.42,'Die Hochzeit fällt aus!'),
    (9,2.47,'Stella',0,1.04,1.42,'Die Party bleibt!'),
    (10,1.10,'Bruno',1,1.04,0.98,'Ich muss für zwölf Hochzeiten abwaschen?'),
]
if __name__=='__main__':
    from piper_tts import PiperVoice, SynthesisConfig
    folder=Path(__file__).parent/'ton'
    folder.mkdir(exist_ok=True)
    m=Path(sys.argv[1])
    male=PiperVoice.load(m/'de_DE-thorsten_emotional-medium.onnx')
    for idx,(i,start,role,emotion,length,pitch,line) in enumerate(lines):
        if idx in (1,6,9,15): continue  # kurze Ausrufe aus den Vidu-Szenen
        voice=male
        cfg=SynthesisConfig(speaker_id=emotion, length_scale=length, noise_scale=.62, noise_w_scale=.49)
        samples=np.concatenate([a.audio_int16_array for a in voice.synthesize(line, syn_config=cfg)])
        hz=voice.config.sample_rate
        sel=np.flatnonzero(abs(samples.astype(float))>390)
        samples=samples[max(0,sel[0]-int(.045*hz)):sel[-1]+int(.10*hz)]
        with wave.open(str(folder/f'{idx:02}.wav'),'wb') as out:
            out.setparams((1,2,hz,0,'NONE','NONE'))
            out.writeframes(samples.tobytes())
        print(i,idx,start,round(start+len(samples)/hz,2),line,flush=True)
