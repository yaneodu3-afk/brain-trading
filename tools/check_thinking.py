"""초파리의 생각을 앱의 신경망 코드 없이 다시 계산해 저장된 값과 맞춰 본다. 저장된 가중치와 시세 파일만 읽고 아무것도 바꾸지 않는다.

    python3 tools/check_thinking.py 앱폴더
"""
import json,math,sys,pathlib,statistics as st
L=pathlib.Path(sys.argv[1])/'state'; d=json.loads((L/'team.json').read_text()); H=8
KEYS=['pick','macro','filings','chart','risk','rules','study','judge']
def think(w,x):
    n=len(x); assert len(w)==(n+2)*H+1
    h=[math.tanh(sum(x[i]*w[i*H+j] for i in range(n))+w[n*H+j]) for j in range(H)]
    return h,math.tanh((sum(h[j]*w[(n+1)*H+j] for j in range(H))+w[-1])/2)
worst={'h':0,'vote':0,'p':0}; count=0; skipped=set(); asleep=0; causal=[]; flip=0
for t in d['thoughts']:
    for k,c in t['cells'].items():
        f=d['seats'][k]
        if not f or max(f.get('sat',''),f.get('edited',''))>t['at']: skipped.add(k); continue
        h,v=think(f['w'],c['x'])
        if k=='filings' and not any(c['x']): v=0.; asleep+=1
        worst['h']=max(worst['h'],*(abs(a-b) for a,b in zip(h,c['h']))); worst['vote']=max(worst['vote'],abs(v-c['vote'])); count+=1
        if k!='judge':
            # 불빛이 가장 센 입력과 가장 약한 입력을 하나씩 꺼 보고 의견이 얼마나 달라지는지 잰다.
            o=sorted(range(len(c['x'])),key=lambda i:abs(c['x'][i])); r=[]
            for i in (o[-1],o[0]):
                x=list(c['x']); x[i]=0; r.append(abs(think(f['w'],x)[1]-v))
            if any(c['x']): causal.append(r)
    if 'judge' in t['cells'] and d['seats']['judge'] and 'judge' not in skipped:
        worst['p']=max(worst['p'],abs(.5+.5*think(d['seats']['judge']['w'],t['cells']['judge']['x'])[1]-t['p']))
        says=[t['says'].get(k,0) for k in KEYS[:-1]]; assert all(abs(a-b)<.0015 for a,b in zip(says,t['cells']['judge']['x'])),'판단 자리의 입력이 일곱 의견과 다름'
print(f"판단 {len(d['thoughts'])}개, 신경망 계산 {count}번 검산. 가장 큰 차이: 중간 세포 {worst['h']:.4f}, 의견 {worst['vote']:.4f}, 최종 점수 {worst['p']:.4f} (저장은 소수 셋째 자리까지)")
print('판단 뒤에 온 초파리라 뺀 자리:',sorted(skipped) or '없음','· 볼 공시가 없어 의견 0인 경우',asleep)
print(f"가장 밝은 입력을 끄면 의견이 평균 {st.mean(a for a,_ in causal):.3f}, 가장 어두운 입력을 끄면 {st.mean(b for _,b in causal):.3f} 움직임. 밝은 쪽이 더 크게 움직인 비율 {sum(a>b for a,b in causal)}/{len(causal)}")
# 차트 자리의 첫 네 입력(1, 5, 20, 60일 등락)이 진짜 종가에서 나왔는지: 방향과 순서를 종가 파일로 다시 잰다.
same=all_=0; vals=[]
for t in d['thoughts']:
    c=t['cells'].get('chart'); p=L/'public'/'arena'/(t['key'].replace('.','_')+'.json')
    if not c or not p.is_file(): continue
    rows=[r for r in json.loads(p.read_text()) if r[0]<t['at'][:10]]; close=[r[1] for r in rows]; 
    for i,n in enumerate((1,5,20,60)):
        r=math.log(close[-1]/close[-1-n]); all_+=1; same+=(r>0)==(c['x'][i]>0) or abs(c['x'][i])<.01
    wide=math.sqrt(sum(math.log(close[-1-j]/close[-2-j])**2 for j in range(60))/60); vals.append((c['x'][2],math.log(close[-1]/close[-21])/wide/20**.5))
mx,my=(st.mean(v) for v in zip(*vals)); r=sum((a-mx)*(b-my) for a,b in vals)/math.sqrt(sum((a-mx)**2 for a,_ in vals)*sum((b-my)**2 for _,b in vals))
print(f"차트 자리가 본 등락의 방향이 실제 종가와 같은 경우 {same}/{all_}, 20일 등락의 상관 {r:.3f}")
votes={k:[t['cells'][k]['vote'] for t in d['thoughts'] if k in t['cells'] and k not in skipped] for k in KEYS}
print('자산마다 의견이 달라지는지(최소~최대):',{k:f'{min(v):.2f}~{max(v):.2f}' for k,v in votes.items() if v})
