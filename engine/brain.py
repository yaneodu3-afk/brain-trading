"""NumPy equity adapter. Plasticity adapted from fly_trader/brain/plastic.py (MIT).
Copyright (c) 2026 fly-trader contributors. See models/LICENSE.fly-trader.
"""
from pathlib import Path
from functools import lru_cache
import base64
import zlib

import numpy as np
from . import edition, watch

BASE = Path(__file__).resolve().parents[1] / "models"
FOUNDERS = [192, 184, 187, 195, 185, 196, 180, 191]
with np.load(BASE / 'fafb783.npz', allow_pickle=False) as raw:
    I, J, W = raw['i'], raw['j'], raw['weights']
    KC, MB = map(int, raw['shape'])
    N_APP, N_AV = int(raw['approach']), int(raw['avoid'])
SIGN = np.zeros(MB)
SIGN[:N_APP] = 1 / N_APP
SIGN[N_APP:N_APP+N_AV] = -1 / N_AV
# Degree normalization keeps high-degree output cells from swamping the readout.
W = W / np.sqrt(np.maximum(1, np.bincount(J, W**2, minlength=MB)[J]))
PROJ = np.random.default_rng(783).normal(0, .32, (KC, 25)).astype(np.float32)
W_NORM = np.linalg.norm(W)


@lru_cache(None)
def circuit(ident):
    if ident not in FOUNDERS:
        raise ValueError("지원하지 않는 가중치입니다.")
    with np.load(BASE / f"league-{ident}.npz", allow_pickle=False) as f:
        return dict(f)


def decode(value):
    if not value:
        return np.zeros_like(W)
    return np.frombuffer(zlib.decompress(base64.b64decode(value)), dtype='<f4').astype(float)


def encode(arr):
    return base64.b64encode(zlib.compress(arr.astype('<f4').tobytes(), 1)).decode()


def stock_signal(ident, obs, trace=None, caution=1.):
    """Compact feedforward rate approximation using saved league_v8 KC→MBON weights."""
    if edition.PUBLIC:
        return 0.   # these weights may not be passed on, so a shared copy runs the FlyWire circuit alone
    c = circuit(ident)
    drive = np.einsum('ij,j->i', c['projection'], obs)
    count = int(drive.size * float(c['sparsity']))
    active = np.argpartition(drive, -count)[-count:]
    current = float(c['drive']) * (1 + .5 * np.tanh(drive[active]))
    # Interspike interval for a constant driving current, plus 2 ms refractory time.
    rates = np.where(current > 1, 1 / (2 + 20 * np.log1p(1 / np.maximum(current-1, 1e-6))), 0)
    output = np.einsum('ij,j->i', c['W'][:, active], rates) * float(c['tau'])
    spread = output[c['approach']].mean() - caution*output[c['avoid']].mean()
    if trace is not None:
        try:
            readout = np.zeros(len(output), bool)
            readout[c['approach']] = readout[c['avoid']] = True
            terms = c['W'][:, active] * rates * float(c['tau'])
            j, idx = np.nonzero(terms)
            trace['league'] = watch.circuit(active[rates != 0], (active[idx], j, terms[j, idx]),
                                             output, len(drive), readout)
        except Exception:
            trace.clear()
    return float(np.tanh(spread * 6))


def activate(obs, delta, trace=None, caution=1.):
    drive = np.einsum('ij,j->i', PROJ, obs)
    winners = np.argpartition(drive, -259)[-259:]
    k = np.zeros(KC)
    k[winners] = 1 + .5 * np.tanh(drive[winners])
    u = np.bincount(J, (W + delta) * k[I], minlength=MB)
    m = np.tanh(u)
    if trace is not None:
        try:
            trace['fafb'] = watch.circuit(winners, (I, J, (W + delta) * k[I]), m, KC, SIGN != 0)
        except Exception:
            trace.clear()
    return k, m, float(m @ (SIGN if caution == 1 else np.where(SIGN < 0, SIGN*caution, SIGN)))


def infer(fly, features, delta, trace=None):
    obs = np.asarray(features, dtype=np.float32)
    # Only a personal brain carries these. Without them this is the shared function, unchanged.
    caution = fly.get('caution', 1.)
    if 'gain' in fly:
        obs = np.clip(obs*np.asarray(fly['gain'], dtype=np.float32), -1, 1)
    tank = stock_signal(fly['root'], obs, trace, caution)
    _, _, fafb = activate(obs, delta, trace, caution)
    neural = np.tanh(3.5 * fafb + tank)
    return float(neural), round(tank, 5), round(fafb, 5)


def reinforce(fly, examples):
    """Update only tagged, anatomically present connections, after observing the next price.
    examples are tuples of (past observation, past prediction, net return).
    """
    if not examples:
        return
    d = decode(fly['plastic'])
    change = np.zeros_like(d)
    mistakes = []
    for x, prediction, result in examples:
        trace = {} if watch.enabled() else None
        k, m, _ = activate(np.asarray(x, dtype=np.float32), d, trace)
        error = float(np.clip(result - prediction, -.5, .5))
        mistakes.append(error)
        g = SIGN * (1 - m * m)
        change += k[I] * g[J] * error
        if trace:
            watch.emit('learn', '수익률과 예측 오차', '새로 확인한 수익률로 이전 예측의 오차를 계산합니다.',
                       f'예측 {prediction:+.3%} · 관측 {result:+.3%} · 학습 오차 {error:+.3%}',
                       fly=fly['name'], trace=trace)
    change *= (1.5 + fly['drive'] / 100) / len(examples)
    cap = .001 * W_NORM
    change *= min(1., cap / max(1e-12, np.linalg.norm(change)))
    d = np.clip(d * .997 + change, -W, 2 * W)
    fly['plastic'] = encode(d)
    fly['updates'] += 1
    fly['error'] = round(float(np.mean(mistakes)), 7)
    fly['food'] = round(float(np.clip(fly['food'] * .995 + fly['error'] * 220, 0, 100)), 2)

