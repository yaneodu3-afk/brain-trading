# 브레인 트레이딩 사무실 화면

실전매매 화면에 끼우는 3D 사무실입니다. 앱 코드 없이 따로 만든 부품이라 **아직 실제 앱, 실제 AI, 실제 주문과 연결되어 있지 않습니다.**

## 시험용 화면 보기

깃허브에서 받았다면 먼저 `npm run setup` 으로 three.js를 받습니다.

`npm run demo` 를 실행하고 http://127.0.0.1:18500/demo/ 를 엽니다. 이름, 수익률, 신경망 신호는 모두 가짜입니다.

## 앱에 끼우기

`src` 와 `vendor` 폴더를 앱의 정적 파일 자리에 나란히 복사합니다. `demo` 는 복사하지 않습니다.

```html
<link rel="stylesheet" href="/office/src/office.css">
<div id="office" style="height: 80vh"></div>
<script type="module">
  import { mountOffice } from '/office/src/office.js';
  mountOffice(document.getElementById('office'), adapter);
</script>
```

`adapter` 는 앱이 만듭니다. 없는 기능은 화면에 "연결되지 않았습니다"라고 나옵니다. 실패하면 사용자에게 보여 줄 문장으로 `Error` 를 던집니다.

| 이름 | 하는 일 |
| --- | --- |
| `subscribe(cb)` | 상태가 바뀔 때마다 `cb({ workers, rules, nextReviewAt, notice })`. 그만 받는 함수를 돌려준다 |
| `dismiss(id)` | 직원을 내보낸다 |
| `startTest(seat)` | 빈자리에 새 지원자를 앉혀 10분 시험을 시작한다 |
| `applyCircuit(id, patch)` | 회로를 저장한다 |
| `designCircuit(id, text)` | 실제 AI에 물어 `{ patch, message }` 를 돌려준다 |
| `saveRules(rules)` | 성과 점검 기준을 저장한다 |

직원 한 명의 모양:

```js
{
  id: 'w1', seat: 0,                  // 자리 0~7
  status: 'working',                  // working | testing | empty
  name: '가온', testEndsAt: null,     // 시험이 끝나는 시각(ms)
  stats: { returnPct: 1.2, trades: 5 }, // 지난 점검 이후 성적
  screen: { title: '', lines: [''], source: '', updatedAt: 0, series: [0, 1] },
  activity: { news: 1 },              // 지금 켜진 정도 0~1
  circuit: {
    nodes: [{ id: 'news', label: '뉴스', kind: 'input' }], // input | relay | output
    edges: [{ from: 'news', to: 'buy', weight: 0.4 }],     // -1~1
    rewards: [{ action: 'loss', label: '손실', level: -2 }], // -3~3
  },
}
```

`patch` 는 `{ rewards: { loss: -3 }, edges: [{ from, to, weight }] }` 입니다.

## 앱 서버가 지켜야 할 것

- 주문 판단에는 `status` 가 `working` 인 직원만 참여시킵니다. 화면에서 막는 것만으로는 부족합니다.
- n분 점검은 `src/review.js` 의 규칙대로 서버에서 돌립니다. 브라우저를 닫으면 화면은 멈춥니다.
- `dismiss` 는 새 판단만 멈춥니다. 이미 가진 종목과 손절 규칙은 앱의 기존 방식대로 계속 관리해야 합니다.
- AI가 준 회로도 저장 전에 `normalizePatch` 로 다시 검사합니다.
- 주문 한도와 안전장치는 이 부품이 다루지 않습니다. API 키를 `adapter` 상태에 넣지 마세요.

색은 `--bo-bg`, `--bo-panel`, `--bo-text`, `--bo-sub`, `--bo-line`, `--bo-glow`, `--bo-good`, `--bo-bad` 로 앱에 맞춥니다.

## 시험

`npm test` 는 규칙을, `node test/ui.mjs walk` 는 브라우저 화면을 시험합니다(`walk`, `brain`, `shoot`, `review` 네 부분, Playwright 필요).

3D는 [three.js](https://threejs.org) 0.188.0(MIT)을 씁니다. 화면 확인 순서는 [cursor/plugins](https://github.com/cursor/plugins) 의 `control-ui` 를 참고했고, 그 코드는 들어 있지 않습니다.

## 이 앱에서 더한 것

처음 받은 부품(0.1.0)에 아래를 더했습니다. 옵션 없이 부르면 자리는 처음처럼 여덟 개입니다.

`mountOffice(host, adapter, { plan, onpick })`

- `plan`: `wide` 와 `tall`(폭 560px 아래)은 뒷벽부터 앞으로 오는 줄마다 자리 번호, `parts` 는 `{ name, color, seats }`, `shirts` 는 자리마다 옷 색입니다.
- `onpick(seat)`: 직원의 창을 열면 자리 번호, 닫으면 `null` 을 받습니다.
- 돌려주는 값에 `speak(seat, text)`, `hush()`, `mood(seat, word, cls)`, `look(seat)`, `board({ big, series })`, `pass(from, to, vote)`, `stamp(text)` 가 있습니다.
- 직원의 `kind: 'staff'` 는 신경망 없이 규칙대로 일하는 자리입니다. 머리가 투명하지 않고, 내보낼 수 없고, 누르면 컴퓨터가 열립니다.
- `adapter.stopRules()` 가 있으면 성과 점검 창에 끄는 단추가 나옵니다.
- 화면 밖에 있을 때는 그리지 않습니다.
