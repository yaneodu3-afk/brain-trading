"""English to Korean. Local processing only, separate from financial signal calculation."""
from hashlib import sha256
import os
from pathlib import Path
import re
import threading
from . import usage
from .sources import Unavailable

BASE=Path(__file__).resolve().parents[1]/'models'/'en_ko'
VERSION='Argos EN→KO 1.1'
RUNTIME=None
LOCK=threading.Lock()


def english(text):
    return len(re.findall('[A-Za-z]',text))>=3 and not re.search('[가-힣]{2}|[ぁ-ヿ]|[\u4e00-\u9fff]',text)


def runtime():
    global RUNTIME
    if RUNTIME is None:
        try:
            import ctranslate2
            import sentencepiece
            RUNTIME=(sentencepiece.SentencePieceProcessor(model_file=str(BASE/'sentencepiece.model')),
                     ctranslate2.Translator(str(BASE/'model'),device='cpu',intra_threads=3,inter_threads=1,compute_type='int8'))
        except (OSError,RuntimeError,ValueError,ImportError):
            raise Unavailable('이 Mac의 한국어 번역 모델 설치를 확인하세요.') from None
    return RUNTIME


def fingerprint(s):
    return sha256((VERSION+'-2\n'+s).encode()).hexdigest()


def split(text):
    segments=[]
    for paragraph in text.splitlines():
        for sentence in re.split(r'(?<=[.?!])\s+(?=[A-Z0-9“"])',paragraph.strip()):
            if not sentence:
                continue
            while len(sentence)>450:
                i=sentence.rfind(' ',120,450)
                if i<0:
                    i=450
                segments.append(sentence[:i])
                sentence=sentence[i:].lstrip()
            if sentence:
                segments.append(sentence)
    return segments


def numbers(s):
    return re.findall(r'\d+(?:\.\d+)?%?',s.replace(',',''))


def translate(meter,lines):
    result=list(lines)
    work={}
    reused=0
    for i,line in enumerate(lines):
        if not english(line):
            continue
        cached=meter.get(fingerprint(line))
        if cached is None:
            work.setdefault(line,[]).append(i)
        else:
            result[i]=cached
            reused+=1
    usage.record('reuse',reused)
    with LOCK:
        if work:
            codec,model=runtime()
            messages=list(work)
            for pos in range(0,len(messages),8):
                batch=messages[pos:pos+8]
                inputs=codec.encode(batch,out_type=str)
                outputs=model.translate_batch(inputs,beam_size=3,max_input_length=512,max_decoding_length=512,
                                              no_repeat_ngram_size=4)
                usage.record('translate',len(batch),sum(map(len,batch)))
                save=[]
                for line,output in zip(batch,outputs):
                    value=codec.decode(output.hypotheses[0]).strip()
                    if not value:
                        continue
                    for i in work[line]:
                        result[i]=value
                    save.append((fingerprint(line),value))
                if save:
                    meter.put(save)
    return result


def translate_page(meter,parts):
    trans=translate(meter,parts)
    return [dict(original=x,korean=y,translated=english(x) and x!=y,
                 check=numbers(x)!=numbers(y) or bool(re.search(r'\b(?:million|billion|trillion|thousand)\b',x,re.I)))
            for x,y in zip(parts,trans)]

