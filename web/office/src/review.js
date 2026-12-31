// n분마다 하는 성과 점검. 화면이 닫혀도 돌아야 하므로 앱의 서버에서 불러야 한다.
export const RULE_LIMITS = {
  everyMinutes: { min: 1, max: 1440, step: 1 },
  minReturnPct: { min: -100, max: 100, step: 0.1 },
  minTrades: { min: 1, max: 1000, step: 1 },
};

export function validateRules(rules) {
  const errors = [];
  for (const [key, lim] of Object.entries(RULE_LIMITS)) {
    const v = rules?.[key];
    if (typeof v !== 'number' || !Number.isFinite(v) || v < lim.min || v > lim.max) errors.push(key);
    else if (lim.step === 1 && !Number.isInteger(v)) errors.push(key);
  }
  return errors;
}

// 시험을 통과해 자리에 앉은 직원만 주문 판단에 참여한다.
export const canJudge = (worker) => worker?.status === 'working';

export const isReviewDue = (lastReviewAt, now, rules) =>
  now - lastReviewAt >= rules.everyMinutes * 60_000;

// stats 는 "지난 점검 이후" 성적이다. 한 번에 가장 나쁜 한 명만 교체한다.
export function reviewWorkers(workers, rules) {
  if (validateRules(rules).length) throw new Error('점검 기준이 올바르지 않습니다');
  const results = workers.filter(canJudge).map((w) => {
    const s = w.stats;
    if (!s || !Number.isFinite(s.returnPct) || !Number.isFinite(s.trades)) {
      return { id: w.id, verdict: 'wait', reason: '성적 데이터 없음' };
    }
    if (s.trades < rules.minTrades) {
      return { id: w.id, verdict: 'wait', reason: `거래 ${s.trades}건, ${rules.minTrades}건부터 평가` };
    }
    if (s.returnPct >= rules.minReturnPct) return { id: w.id, verdict: 'keep', reason: '기준 통과' };
    return { id: w.id, verdict: 'below', returnPct: s.returnPct, reason: `수익률 ${s.returnPct}% < 기준 ${rules.minReturnPct}%` };
  });
  const worst = results.filter((r) => r.verdict === 'below').sort((a, b) => a.returnPct - b.returnPct)[0];
  if (worst) worst.verdict = 'replace';
  return results;
}
