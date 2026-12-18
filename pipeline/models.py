"""The three contenders. All read the same feature tables (design.py) and implement the same interface.

  baseline     Elo (games), season average with a +-1.28 std band (players). Nothing is trained.
  statistical  calibrated logistic regression + ridge margin (games);
               players = predicted minutes x per-minute rate, rate from a Poisson regression on shrunk
               per-minute features, spread from a negative binomial dispersion fitted on the training set.
  mlp          small PyTorch MLP on the same matrix. Players: mean and spread per stat (Gaussian NLL).
               Games: win logit plus margin mean and spread. Trained on CPU in seconds.

Interface: fit(games_train, players_train), predict_games(games) -> DataFrame, predict_players(rows) -> dict.
Intervals are 80 percent (Z = 1.2816) from each model's own predictive distribution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import nbinom
from sklearn.linear_model import LogisticRegression, PoissonRegressor, Ridge

from . import elo as elo_mod
from .design import game_features, minutes_features, player_features
from .features import STATS

Z80 = 1.2815515655446004
INTERVAL_LEVEL = 0.8

BASELINE, STATISTICAL, MLP = "baseline", "statistical", "mlp"
MODEL_IDS = [BASELINE, STATISTICAL, MLP]
VERSIONS = {  # (game version, player version). Baseline player v1 was a +-1 std band; v2 is the 80 percent band.
    BASELINE: ("elo_v1", "season_avg_v2"),
    STATISTICAL: ("logit_v1", "poisson_nb_v1"),
    MLP: ("mlp_v1", "mlp_v1"),
}
KINDS = {BASELINE: "baseline", STATISTICAL: "statistical", MLP: "neural"}


class Prep:
    """Median impute, standardise, clip. Fitted on training rows only."""

    def fit(self, X: pd.DataFrame) -> "Prep":
        self.cols = list(X.columns)
        self.med = X.median()
        Xf = X.fillna(self.med)
        self.mu = Xf.mean()
        self.sd = Xf.std().replace(0, 1.0).fillna(1.0)
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        Z = (X[self.cols].fillna(self.med) - self.mu) / self.sd
        return Z.clip(-5, 5).to_numpy(dtype=np.float32)


def _interval(mean: np.ndarray, low: np.ndarray, high: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({"pred": mean, "low": np.maximum(low, 0.0), "high": high})


# ------------------------------------------------------------------ baseline

class BaselineModel:
    name = BASELINE

    def __init__(self, injury: bool = True) -> None:
        self.injury = injury  # accepted for a uniform interface. The baseline never reads injury features.

    def fit(self, games: pd.DataFrame, players: pd.DataFrame) -> "BaselineModel":
        return self

    def predict_games(self, g: pd.DataFrame) -> pd.DataFrame:
        pm = [elo_mod.from_diff(d) for d in g["elo_diff"]]
        return pd.DataFrame({"home_prob": [p for p, _ in pm], "margin": [m for _, m in pm]}, index=g.index)

    def predict_players(self, p: pd.DataFrame) -> dict[str, pd.DataFrame]:
        out = {}
        for s in STATS:
            base, sd = p[f"{s}_base"].to_numpy(), p[f"{s}_std20"].to_numpy()
            out[s] = _interval(base, base - Z80 * sd, base + Z80 * sd).set_index(p.index)
        return out


# ------------------------------------------------------------------ statistical

def _fit_alpha(y: np.ndarray, mu: np.ndarray) -> float:
    from scipy.optimize import minimize_scalar

    def nll(log_a: float) -> float:
        r = 1.0 / np.exp(log_a)
        return -nbinom.logpmf(np.round(y), r, r / (r + mu)).sum()

    return float(np.exp(minimize_scalar(nll, bounds=(np.log(1e-3), np.log(5.0)), method="bounded").x))


def _nb_interval(r: float, prob: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Integer interval whose tail masses are closest to 10 percent each, so coverage is near 80 percent.

    Plain ppf(0.1)..ppf(0.9) is always at least 80 percent and for small counts often 90, which would make
    the interval record flatter the model."""
    q = (1 - INTERVAL_LEVEL) / 2
    k = nbinom.ppf(q, r, prob)                      # smallest k with F(k) >= q: tail below k is < q
    lo = np.where(np.abs(nbinom.cdf(k, r, prob) - q) < np.abs(nbinom.cdf(k - 1, r, prob) - q), k + 1, k)
    k = nbinom.ppf(1 - q, r, prob)                  # smallest k with F(k) >= 1-q: tail above k is <= q
    hi = np.where(np.abs(1 - nbinom.cdf(k - 1, r, prob) - q) < np.abs(1 - nbinom.cdf(k, r, prob) - q), k - 1, k)
    return lo, np.maximum(hi, lo)


@dataclass
class StatisticalModel:
    name: str = STATISTICAL
    l2_logit: float = 2.0
    ridge_alpha: float = 30.0
    poisson_alpha: float = 0.01
    min_clip: tuple[float, float] = (4.0, 44.0)
    alpha_nb: dict[str, float] = field(default_factory=dict)
    injury: bool = True  # Phase 1.6 injury inputs on or off. The ablation runs both on identical rows.

    def __post_init__(self) -> None:
        self.GF, self.PF, self.MF = game_features(self.injury), player_features(self.injury), minutes_features(self.injury)

    def fit(self, games: pd.DataFrame, players: pd.DataFrame) -> "StatisticalModel":
        if len(games):
            self.gp = Prep().fit(games[self.GF])
            Xg = self.gp.transform(games[self.GF])
            self.logit = LogisticRegression(alpha=self.l2_logit, max_iter=1000).fit(Xg, games["home_win"].astype(int))
            self.margin = Ridge(alpha=self.ridge_alpha).fit(Xg, games["margin"])
        played = players[players["min"].notna() & (players["min"] > 0)]
        self.mp = Prep().fit(played[self.MF])
        self.minutes = Ridge(alpha=self.ridge_alpha).fit(self.mp.transform(played[self.MF]), played["min"])
        self.pp = Prep().fit(played[self.PF])
        Xp = self.pp.transform(played[self.PF])
        pm = self._minutes(played)
        self.rate: dict[str, PoissonRegressor] = {}
        for s in STATS:
            y = played[s].to_numpy() / played["min"].to_numpy()
            self.rate[s] = PoissonRegressor(alpha=self.poisson_alpha, max_iter=500).fit(Xp, y, sample_weight=played["min"].to_numpy())
            mu = pm * self.rate[s].predict(Xp)
            # maximum likelihood NB dispersion, Var = mu + alpha * mu^2. Absorbs minutes uncertainty too.
            self.alpha_nb[s] = _fit_alpha(played[s].to_numpy(), np.maximum(mu, 0.05))
        return self

    def _minutes(self, p: pd.DataFrame) -> np.ndarray:
        return np.clip(self.minutes.predict(self.mp.transform(p[self.MF])), *self.min_clip)

    def predict_games(self, g: pd.DataFrame) -> pd.DataFrame:
        X = self.gp.transform(g[self.GF])
        return pd.DataFrame({"home_prob": self.logit.predict_proba(X)[:, 1], "margin": self.margin.predict(X)}, index=g.index)

    def predict_players(self, p: pd.DataFrame) -> dict[str, pd.DataFrame]:
        Xp = self.pp.transform(p[self.PF])
        pm = self._minutes(p)
        out = {}
        for s in STATS:
            mu = np.maximum(pm * self.rate[s].predict(Xp), 0.05)
            r = 1.0 / self.alpha_nb[s]
            prob = r / (r + mu)
            lo, hi = _nb_interval(r, prob)
            out[s] = _interval(mu, lo, hi).set_index(p.index)
        return out


# ------------------------------------------------------------------ MLP

def _torch():
    import torch
    torch.set_num_threads(1)
    return torch


@dataclass
class MlpModel:
    name: str = MLP
    seed: int = 7
    player_hidden: tuple[int, int] = (64, 32)
    game_hidden: tuple[int, int] = (16, 8)
    player_epochs: int = 12
    game_epochs: int = 60
    lr: float = 3e-3
    weight_decay: float = 1e-2
    dropout: float = 0.1
    batch: int = 256
    game_batch: int = 32
    injury: bool = True

    def __post_init__(self) -> None:
        self.GF, self.PF = game_features(self.injury), player_features(self.injury)

    def _net(self, d_in: int, hidden: tuple[int, int], n_out: int):
        torch = _torch()
        nn = torch.nn
        return nn.Sequential(nn.Linear(d_in, hidden[0]), nn.SiLU(), nn.Dropout(self.dropout),
                             nn.Linear(hidden[0], hidden[1]), nn.SiLU(), nn.Linear(hidden[1], n_out))

    def _train(self, net, X: np.ndarray, Y: np.ndarray, loss_fn, epochs: int, batch: int) -> None:
        torch = _torch()
        gen = torch.Generator().manual_seed(self.seed)
        Xt, Yt = torch.from_numpy(X), torch.from_numpy(Y.astype(np.float32))
        opt = torch.optim.AdamW(net.parameters(), lr=self.lr, weight_decay=self.weight_decay)
        steps = epochs * int(np.ceil(len(X) / batch))
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=self.lr, total_steps=steps)
        net.train()
        for _ in range(epochs):
            perm = torch.randperm(len(X), generator=gen)
            for i in range(0, len(X), batch):
                idx = perm[i:i + batch]
                opt.zero_grad()
                loss_fn(net(Xt[idx]), Yt[idx]).backward()
                opt.step()
                sched.step()
        net.eval()

    def fit(self, games: pd.DataFrame, players: pd.DataFrame) -> "MlpModel":
        torch = _torch()
        F = torch.nn.functional
        if len(games):
            torch.manual_seed(self.seed)
            self.gp = Prep().fit(games[self.GF])
            Xg = self.gp.transform(games[self.GF])
            Yg = np.stack([games["home_win"].to_numpy(), games["margin"].to_numpy() / 12.0], axis=1)

            def g_loss(out, y):
                sigma = F.softplus(out[:, 2]) + 0.05
                nll = 0.5 * (2 * torch.log(sigma) + ((y[:, 1] - out[:, 1]) / sigma) ** 2).mean()
                return F.binary_cross_entropy_with_logits(out[:, 0], y[:, 0]) + 0.5 * nll

            self.gnet = self._net(Xg.shape[1], self.game_hidden, 3)
            self._train(self.gnet, Xg, Yg, g_loss, self.game_epochs, self.game_batch)

        played = players[players["min"].notna() & (players["min"] > 0)]
        torch.manual_seed(self.seed)
        self.pp = Prep().fit(played[self.PF])
        Xp = self.pp.transform(played[self.PF])
        self.scale = np.array([played[s].mean() for s in STATS], dtype=np.float32)
        Yp = played[STATS].to_numpy(dtype=np.float32) / self.scale

        def p_loss(out, y):
            mean = out[:, :3] + 1.0
            sigma = F.softplus(out[:, 3:]) + 0.02
            return (0.5 * (2 * torch.log(sigma) + ((y - mean) / sigma) ** 2)).mean()

        self.pnet = self._net(Xp.shape[1], self.player_hidden, 6)
        self._train(self.pnet, Xp, Yp, p_loss, self.player_epochs, self.batch)
        return self

    def predict_games(self, g: pd.DataFrame) -> pd.DataFrame:
        torch = _torch()
        with torch.no_grad():
            out = self.gnet(torch.from_numpy(self.gp.transform(g[self.GF]))).numpy()
        return pd.DataFrame({"home_prob": 1.0 / (1.0 + np.exp(-out[:, 0])), "margin": out[:, 1] * 12.0}, index=g.index)

    def predict_players(self, p: pd.DataFrame) -> dict[str, pd.DataFrame]:
        torch = _torch()
        with torch.no_grad():
            out = self.pnet(torch.from_numpy(self.pp.transform(p[self.PF]))).numpy()
        F = torch.nn.functional
        sigma = F.softplus(torch.from_numpy(out[:, 3:])).numpy() + 0.02
        res = {}
        for i, s in enumerate(STATS):
            mean = np.maximum(out[:, i] + 1.0, 0.0) * self.scale[i]
            sd = sigma[:, i] * self.scale[i]
            res[s] = _interval(mean, mean - Z80 * sd, mean + Z80 * sd).set_index(p.index)
        return res


def make(name: str, **kw: Any):
    return {BASELINE: BaselineModel, STATISTICAL: StatisticalModel, MLP: MlpModel}[name](**kw)
