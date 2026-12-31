// 회로 변경안(patch)을 다루는 순수 함수. 화면과 서버가 같이 쓴다.
export const REWARD_MIN = -3;
export const REWARD_MAX = 3;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);
export const edgeKey = (e) => JSON.stringify([e.from, e.to]);

// 회로에 없는 항목이나 숫자가 아닌 값은 버리고, 버린 이유를 함께 돌려준다.
export function normalizePatch(circuit, patch) {
  const rejected = [];
  const rewards = {};
  const edges = [];
  const actions = new Set((circuit.rewards ?? []).map((r) => r.action));
  const known = new Map((circuit.edges ?? []).map((e) => [edgeKey(e), e]));
  for (const [action, level] of Object.entries(patch?.rewards ?? {})) {
    if (!actions.has(action)) rejected.push(`없는 행동: ${action}`);
    else if (!isNumber(level)) rejected.push(`숫자가 아닌 보상: ${action}`);
    else rewards[action] = clamp(Math.round(level), REWARD_MIN, REWARD_MAX);
  }
  for (const e of patch?.edges ?? []) {
    if (!known.has(edgeKey(e))) rejected.push(`없는 연결: ${e.from} → ${e.to}`);
    else if (!isNumber(e.weight)) rejected.push(`숫자가 아닌 연결 세기: ${e.from} → ${e.to}`);
    else edges.push({ from: e.from, to: e.to, weight: Math.round(clamp(e.weight, -1, 1) * 100) / 100 });
  }
  return { patch: { rewards, edges }, rejected };
}

// 사용자에게 보여 줄 "무엇이 어떻게 바뀌는지" 목록. 그대로인 값은 뺀다.
export function describePatch(circuit, patch) {
  const label = new Map((circuit.nodes ?? []).map((n) => [n.id, n.label]));
  const out = [];
  for (const r of circuit.rewards ?? []) {
    const to = patch.rewards?.[r.action];
    if (to !== undefined && to !== r.level) out.push({ what: `${r.label} 보상`, from: r.level, to });
  }
  const next = new Map((patch.edges ?? []).map((e) => [edgeKey(e), e.weight]));
  for (const e of circuit.edges ?? []) {
    const to = next.get(edgeKey(e));
    if (to !== undefined && to !== e.weight) {
      out.push({ what: `${label.get(e.from) ?? e.from} → ${label.get(e.to) ?? e.to}`, from: e.weight, to });
    }
  }
  return out;
}

export function applyPatch(circuit, patch) {
  const next = new Map((patch.edges ?? []).map((e) => [edgeKey(e), e.weight]));
  return {
    ...circuit,
    rewards: (circuit.rewards ?? []).map((r) => ({ ...r, level: patch.rewards?.[r.action] ?? r.level })),
    edges: (circuit.edges ?? []).map((e) => ({ ...e, weight: next.get(edgeKey(e)) ?? e.weight })),
  };
}
