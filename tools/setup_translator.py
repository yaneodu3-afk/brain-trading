"""Install only numerical weights, vocabulary and attribution for the private local reader."""
import hashlib
from pathlib import Path
import ssl
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile
import certifi

folder=Path(__file__).resolve().parents[1]/'models'/'en_ko'
URL='https://argos-net.com/v1/translate-en_ko-1_1.argosmodel'
DIGEST='e03d8e65e6d44525ec5808c3409fcf8728c76c2c76925372b6d3dc3278de17fc'
FILES=['README.md','metadata.json','sentencepiece.model','model/shared_vocabulary.txt','model/model.bin']


def main():
    if all((folder/f).is_file() for f in FILES):
        return
    print('로컬 한국어 번역 모델을 준비합니다.')
    with tempfile.TemporaryFile() as data:
        with urlopen(URL,context=ssl.create_default_context(cafile=certifi.where()),timeout=90) as res:
            data.write(res.read(135_000_000))
        data.seek(0)
        if hashlib.file_digest(data,'sha256').hexdigest()!=DIGEST:
            raise ValueError('번역 모델 파일을 확인하세요.')
        with ZipFile(data) as z:
            for name in FILES:
                path=folder/name
                path.parent.mkdir(parents=True,exist_ok=True)
                body=z.read('en_ko/'+name)
                temp=path.with_suffix('.partial')
                temp.write_bytes(body)
                temp.replace(path)


if __name__=='__main__':
    main()
