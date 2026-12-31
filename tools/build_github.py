#!/usr/bin/env python3
"""깃허브에 올릴 폴더를 만든다. 넣을 것만 이름으로 적는다: state, .env, 회원 기록, League 가중치, 개인 메모는 여기에 없다.

    python3 tools/build_github.py 새폴더
"""
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
TAKE = ['app.py', 'requirements.txt', 'models/fafb783.npz', 'models/LICENSE.fly-trader', 'docs/features.html', 'docs/overview.svg', 'fixtures/kr.json', 'fixtures/us.json', 'fixtures/us_pbr.json',
        'tools/brain_launcher.swift', 'tools/build_install_mac.sh', 'tools/setup_translator.py', 'tools/출처와 라이선스.txt', 'tools/build_github.py', 'tools/check_thinking.py',
        'tools/server/install.sh', 'tools/server/send.sh', 'tools/server/open.sh', 'tools/server/books.sh', 'tools/server/proof.sh', 'docs/맥북을 꺼도 돌리기.md']
# 주문이 잠긴 판에서 뜻이 있는 시험만 담는다.
TESTS = ['test_arena.py', 'test_rewards.py', 'test_team.py', 'test_ai.py', 'test_members.py', 'test_weekly.py', 'arena_smoke.py', 'arena_ui.cjs', 'synapse_smoke.py', 'synapse_ui.cjs', 'crew_smoke.py', 'crew_ui.cjs',
         'test_evolve.py', 'test_cloud.py', 'floor_smoke.py', 'floor_ui.cjs']
SECRET = re.compile(r'sk-ant-[A-Za-z0-9]{12}|gh[pousr]_[A-Za-z0-9]{20}|AKIA[0-9A-Z]{12}|BEGIN [A-Z ]*PRIVATE KEY|/Users/(?!runner)[a-z]|[A-Za-z0-9._%+-]+@(?:gmail|naver|daum|kakao)\.com')
START = '''#!/bin/zsh
# 처음 한 번은 필요한 것을 내려받아 몇 분 걸립니다. 다음부터는 바로 켜집니다.
cd "$(dirname "$0")" || exit 1
py=""
for p in python3.12 python3.13 python3.11 python3; do command -v $p >/dev/null && $p -c 'import sys;raise SystemExit(not (3,11)<=sys.version_info[:2]<=(3,13))' && { py=$p; break; }; done
[[ -z "$py" ]] && { echo "Python 3.12가 필요합니다. https://www.python.org/downloads/ 에서 설치한 뒤 다시 여세요."; open "https://www.python.org/downloads/"; read -k1; exit 1; }
[[ -x .venv/bin/python ]] || { echo "처음 준비하는 중입니다."; "$py" -m venv .venv && .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r requirements.txt || { echo "설치하지 못했습니다. 인터넷 연결을 확인하세요."; read -k1; exit 1; }; }
( for i in {1..40}; do sleep 0.5; curl -s -o /dev/null http://127.0.0.1:18419/join && { open http://127.0.0.1:18419; break; }; done ) &
echo "이 창을 닫으면 앱이 꺼집니다."
exec .venv/bin/python app.py
'''
README = '''# Brain trading · 초파리 트레이딩

초파리 열여섯 마리가 한 팀이 되어 코인, 채권, 주식을 두고 의견을 모으는 Mac용 공부·모의투자 앱입니다. 5분마다 새 초파리가 지원해 교육받고 시험을 보고, 앉아 있는 초파리와 겨룹니다. 그 모습을 카메라로 볼 수 있습니다.

**이 판은 실제 주문이 잠겨 있습니다.** 공부와 모의투자용이며 투자 권유가 아닙니다. 지난 시세의 성적은 앞으로의 수익을 보장하지 않습니다.

## 시작하기

1. 초록색 **Code → Download ZIP**으로 내려받아 압축을 풉니다.
2. 폴더 안의 **시작하기.command**를 두 번 누릅니다. 막히면 시스템 설정 → 개인정보 보호 및 보안 → ‘그래도 열기’를 누릅니다.
3. 브라우저가 열리면 아이디와 비밀번호를 정합니다. 한 번만 나오는 복구 코드를 꼭 적어 두세요.

Apple 칩이나 인텔 Mac, macOS 14 이상, [Python 3.11~3.13](https://www.python.org/downloads/)이 필요합니다. 터미널에서는 이렇게 켭니다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

그다음 http://127.0.0.1:18419 를 엽니다. 회원 정보와 기록은 이 Mac의 `state` 폴더에만 저장됩니다.

## 할 수 있는 것

- **초파리 육성 센터** (`/arena`): 교과서 규칙 교육, 모의 거래, 순환 근무, 서로 다른 기간의 시험 세 번, 자리 대결. 시험을 통과하지 않은 초파리는 ‘임시’로 표시합니다.
- **3D 사무실** (`/cash`): 열여섯 마리가 낸 의견과 신경망의 실제 계산, 자리마다 켜고 끄기와 목소리 크기, 시너지. 머리 위의 뇌는 Janelia Male CNS의 실제 신경 536개 모양입니다.
- **스스로 고치기**: 시험지 네 장이 저마다 팀을 꾸려 새로 들어온 종가로 모의 매매를 합니다. 최고점을 새로 쓰면 꼴찌 시험지를 버리고, 고점에서 30% 내려오면 초파리, 시험지, 학습 방식을 모두 바꿉니다.
- **모의 연구 서버** (`cloud/`): 노트북을 꺼도 서버에서 시세를 받아 초파리들의 제안을 단독과 조합으로 시험합니다. 주문 기능과 키가 없습니다. 설치는 `docs/맥북을 꺼도 돌리기.md`에 있습니다.

지난 시세에서 이 팀이 그냥 보유보다 낫다는 증거는 없습니다(네 구간 평균: 열여섯 마리 +10.0% ±8.6, 그냥 보유 +17.2%).
- **시냅스 보상회로** (`/synapse`): 입력, 출력, 보상을 선으로 이어 무엇에 이끌리고 피할지 정합니다. 문장으로도 바꿀 수 있습니다.
- **초파리 관찰실** (`/observe`), 7일 자동 모의투자, 내 모의 계좌, 기업 검색.

## 골라서 더하기

짝 시너지 계산(shapiq)과 말로 설정하기(Claude)는 앱의 계산과 섞이지 않게 따로 설치합니다. 없어도 앱은 돌아갑니다.

```sh
python3 -m venv .venv-lab && .venv-lab/bin/pip install numpy certifi shapiq
python3 -m venv .venv-ai && .venv-ai/bin/pip install anthropic
```

Claude는 [앤트로픽 콘솔](https://platform.claude.com/settings/keys)에서 만든 본인의 키를 앱 화면에 넣어 씁니다. 요금은 본인 계정에서 나갑니다.

## 검사

```sh
.venv/bin/python -m unittest discover -s tests
```

## 출처

- 뇌 모양: [Janelia FlyEM Male CNS v1.0](https://male-cns.janelia.org/) (CC BY 4.0, 가지와 구역 모델을 솎아 씀). 인물: [Microsoft Rocketbox](https://github.com/microsoft/Microsoft-Rocketbox) (MIT). 3D: [three.js](https://threejs.org) 0.188.0 (MIT)
- 신경 연결: [FlyWire FAFB v783](https://codex.flywire.ai/), 뇌 그림: [Janelia Male CNS](https://male-cns.janelia.org/) (CC BY 4.0)
- 학습 수식: [bryceweiner/fly-trader](https://github.com/bryceweiner/fly-trader)(MIT), [nftechie/stonkfly](https://github.com/nftechie/stonkfly)(MIT)
- 내부자 공시: [ZipLime/insider-trading](https://huggingface.co/datasets/ZipLime/insider-trading)(Apache-2.0, 원본 SEC Form 4). 시세: 업비트와 Yahoo Finance의 공개 시세
- 시너지: [shapiq](https://github.com/mmschlk/shapiq)(MIT)
- 육성 방식: [JP모건](https://www.jpmorganchase.com/careers/explore-opportunities/programs/markets-fulltime-analyst)과 [포인트72 아카데미](https://point72.com/point72-academy/)가 공개한 과정, 밀레니엄의 손실 한도로 [보도된 숫자](https://www.efinancialcareers.com/news/millennium-hedge-fund-jobs). 이 회사들과 관계가 없습니다.

자세한 목록은 `tools/출처와 라이선스.txt`에 있습니다.
'''


def main():
    out = Path(sys.argv[1]).resolve()
    if out.exists():
        raise SystemExit(f'이미 있습니다: {out}')
    files = [ROOT/p for p in TAKE]
    files += sorted((ROOT/'engine').glob('*.py'))+sorted((ROOT/'cloud').glob('*.py'))+sorted(p for p in (ROOT/'web').iterdir() if p.suffix in ('.html', '.css', '.js', '.svg', '.png'))
    files += sorted(p for p in (ROOT/'web'/'office').rglob('*') if p.is_file() and p.name != '.DS_Store')
    files += [ROOT/'tests'/n for n in TESTS]
    for p in files:
        to = out/p.relative_to(ROOT)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, to)
    (out/'README.md').write_text(README, encoding='utf-8')
    (out/'시작하기.command').write_text(START, encoding='utf-8')
    (out/'시작하기.command').chmod(0o755)
    (out/'PUBLIC_EDITION').write_text('1\n')
    (out/'.gitignore').write_text('.venv*/\nstate/\n.env\n.env.*\n__pycache__/\n*.pyc\n.DS_Store\noutput/\n/vendor/\nmodels/league-*.npz\nmodels/en_ko/\n')
    bad = [f'{p.relative_to(out)}: {m[0][:16]}…' for p in out.rglob('*') if p.is_file() and p.suffix not in ('.npz', '.png', '.jpg', '.bin') for m in [SECRET.search(p.read_text(encoding='utf-8', errors='ignore'))]
           if m and p.name != 'build_github.py']
    if bad:
        raise SystemExit('올리면 안 되는 것이 있습니다:\n'+'\n'.join(bad))
    print(sum(p.is_file() for p in out.rglob('*')), '개', round(sum(p.stat().st_size for p in out.rglob('*') if p.is_file())/1e6, 1), 'MB', out)


if __name__ == '__main__':
    main()
