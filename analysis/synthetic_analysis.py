#!/usr/bin/env python3
"""
Synthetic Verification and Parametric Identification of the Three-Component
Stochastic RTT Latency Model (Section 5 of the accompanying Radioengineering paper).

Repository: https://github.com/denysyatsenko228/mqtt-gnss-latency
Path:       analysis/synthetic_analysis.py

Implements:
  1. Three-component stochastic latency generator (Eq. 2):
         T = T_min + T_lognorm(mu, sigma) + T_gauss(0, sigma_n)
  2. Publication-ready synthetic histogram (Fig. 10).
  3. Iterative Q-Q linearization criterion over the central bulk z_i in [-2, 2]
     (Eq. 3) and 4-panel vertical Q-Q plot comparison for candidate shifts
     T_min_hat in {4.0, 4.5, 5.0, 5.5} ms (Fig. 11).
  4. Right-branch quantile regression estimators (Eqs. 4a, 4b) and Monte Carlo
     bias validation (N_MC = 1,000 runs, N = 10,000 samples/run, Section 5.2).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Sequence

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats


# =============================================================================
# 1. Model Parameters & Publication Style Configuration
# =============================================================================

@dataclass(frozen=True)
class ModelConfig:
    """Ground-truth parameters of the three-component stochastic RTT model (Eq. 2)."""
    t_min_ms: float = 5.0       # Deterministic hardware/transmission shift T_min [ms]
    mu: float = 1.0             # Lognormal location parameter mu
    sigma: float = 1.1          # Lognormal scale parameter sigma
    sigma_n_ms: float = 0.4     # Additive Gaussian OS/SDR noise std dev sigma_n [ms]
    n_samples: int = 100_000    # Synthetic sample size N for Figs. 10 and 11
    seed: int = 2026            # Fixed PRNG seed for exact reproducibility


def configure_radioengineering_style() -> None:
    """Configure Matplotlib typography to match Radioengineering journal guidelines."""
    matplotlib.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 14,
        "axes.labelsize": 14,
        "axes.titlesize": 14,
        "xtick.labelsize": 13,
        "ytick.labelsize": 13,
        "figure.dpi": 300,
        "savefig.dpi": 600,
    })


# =============================================================================
# 2. Synthetic Data Generation (Eq. 2)
# =============================================================================

def generate_synthetic_rtt(
    n_samples: int,
    t_min_ms: float,
    mu: float,
    sigma: float,
    sigma_n_ms: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Generate a synthetic RTT sample following the three-component model (Eq. 2)."""
    t_lognorm = np.exp(rng.normal(loc=mu, scale=sigma, size=n_samples))
    t_gauss = rng.normal(loc=0.0, scale=sigma_n_ms, size=n_samples) if sigma_n_ms > 0.0 else 0.0
    return t_min_ms + t_lognorm + t_gauss


# =============================================================================
# 3. Iterative Q-Q Linearization Criterion (Eq. 3)
# =============================================================================

def evaluate_qq_shift(
    t_sorted: np.ndarray,
    candidate_shift: float,
    z_bulk_bounds: tuple[float, float] = (-2.0, 2.0),
) -> dict[str, np.ndarray | float | int]:
    """
    Log-transform observations T_i > candidate_shift and compute Q-Q linearity R^2
    both over the central bulk z_i in [-2, 2] (Eq. 3) and over the full sample.
    """
    valid = t_sorted[t_sorted > candidate_shift]
    n_valid = len(valid)
    x_log = np.log(valid - candidate_shift)

    # Standard normal plotting positions z_i = Phi^{-1}((i - 0.5) / N_valid)
    probs = (np.arange(1, n_valid + 1) - 0.5) / n_valid
    z_theo = stats.norm.ppf(probs)

    # Central bulk mask z_i in [-2, 2] per criterion (3)
    z_lo, z_hi = z_bulk_bounds
    bulk_mask = (z_theo >= z_lo) & (z_theo <= z_hi)

    r2_bulk = float(np.corrcoef(z_theo[bulk_mask], x_log[bulk_mask])[0, 1] ** 2)
    r2_full = float(np.corrcoef(z_theo, x_log)[0, 1] ** 2)

    # Linear reference line fitted strictly to the central bulk [-2, 2]
    slope, intercept = np.polyfit(z_theo[bulk_mask], x_log[bulk_mask], 1)

    return {
        "shift": candidate_shift,
        "n_valid": n_valid,
        "z_theo": z_theo,
        "x_log": x_log,
        "r2_bulk": r2_bulk,
        "r2_full": r2_full,
        "slope": float(slope),
        "intercept": float(intercept),
    }


def identify_optimal_shift(
    t_sorted: np.ndarray,
    shift_grid: np.ndarray,
    z_bulk_bounds: tuple[float, float] = (-2.0, 2.0),
) -> tuple[float, float]:
    """Grid search for the optimal deterministic shift T_min_hat* maximizing Eq. (3)."""
    best_shift = float(shift_grid[0])
    best_r2 = -1.0
    for sh in shift_grid:
        res = evaluate_qq_shift(t_sorted, float(sh), z_bulk_bounds=z_bulk_bounds)
        if res["r2_bulk"] > best_r2:
            best_r2 = float(res["r2_bulk"])
            best_shift = float(sh)
    return best_shift, best_r2


# =============================================================================
# 4. Publication Figures: Fig. 10 (Histogram) and Fig. 11 (Q-Q Plots)
# =============================================================================

def plot_fig10_histogram(
    t_synth: np.ndarray,
    output_dir: str,
    x_max: float = 20.0,
) -> str:
    """Generate Fig. 10: Histogram of the synthetic RTT sample in Radioengineering style."""
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    t_vis = t_synth[t_synth <= x_max]
    ax.hist(t_vis, bins=300, color="#1f77b4", edgecolor="none", zorder=3)

    ax.set_xlabel("Round-trip time [ms]")
    ax.set_ylabel("Frequency")
    ax.set_xlim(3.5, x_max)
    ax.set_xticks([5, 10, 15, 20])
    ax.grid(True, linestyle="--", alpha=0.45, color="#b0b0b0", zorder=0)

    png_path = os.path.join(output_dir, "Fig10_synthetic_histogram.png")
    fig.savefig(png_path, dpi=600, bbox_inches="tight")
    plt.close(fig)
    return png_path


def plot_fig11_qq_candidates(
    t_sorted: np.ndarray,
    candidate_shifts: Sequence[float],
    true_shift: float,
    output_dir: str,
) -> tuple[str, list[dict[str, np.ndarray | float | int]]]:
    """
    Generate Fig. 11: 4x1 vertical Q-Q plots for candidate shifts with R^2
    evaluated strictly over the central bulk z_i in [-2, 2] per Eq. (3).
    """
    fig, axes = plt.subplots(len(candidate_shifts), 1, figsize=(5.4, 10.2), sharex=True)
    results = []

    for ax, sh in zip(axes, candidate_shifts):
        res = evaluate_qq_shift(t_sorted, sh, z_bulk_bounds=(-2.0, 2.0))
        results.append(res)

        z = res["z_theo"]
        x_log = res["x_log"]
        r2_bulk = res["r2_bulk"]
        slope = res["slope"]
        intercept = res["intercept"]

        # Preserve all extreme tail points and subsample dense interior for crisp rendering
        n_pts = len(z)
        idx_plot = np.unique(np.concatenate([
            np.arange(0, min(80, n_pts)),
            np.arange(min(80, n_pts), max(n_pts - 80, 0), max(1, n_pts // 1200)),
            np.arange(max(n_pts - 80, 0), n_pts),
        ]))

        ax.scatter(z[idx_plot], x_log[idx_plot], s=16, color="#1f77b4", edgecolors="none", zorder=3)
        ax.plot(z, intercept + slope * z, color="#d62728", lw=1.8, zorder=4)

        shift_label = rf"$\hat{{T}}_{{\mathrm{{min}}}} = {sh:.1f}$ ms"
        if np.isclose(sh, true_shift):
            shift_label += " (true shift)"
        ax.set_title(rf"{shift_label} ($R^2 = {r2_bulk:.4f}$)", pad=5)
        ax.set_ylabel("Sample quantiles")
        ax.set_xlim(-4.3, 4.3)
        ax.grid(False)

    axes[-1].set_xlabel("Theoretical quantiles")
    axes[-1].set_xticks([-4, -2, 0, 2, 4])
    fig.tight_layout(h_pad=0.9)

    png_path = os.path.join(output_dir, "Fig11_qq_shift_candidates_bulk_r2.png")
    fig.savefig(png_path, dpi=600, bbox_inches="tight")
    plt.close(fig)
    return png_path, results


# =============================================================================
# 5. Right-Branch Quantile Regression & Monte Carlo Validation (Section 5.2)
# =============================================================================

def estimate_lognormal_right_branch(t_sample: np.ndarray, t_min_hat: float) -> tuple[float, float]:
    """
    Closed-form right-branch quantile regression estimators (Eqs. 4a, 4b)
    using reference points k in {0, 1, 2} (50.0%, 84.13%, 97.72%).
    """
    x_log = np.log(t_sample[t_sample > t_min_hat] - t_min_hat)
    probs = stats.norm.cdf([0.0, 1.0, 2.0])
    q0, q1, q2 = np.quantile(x_log, probs)

    sigma_hat = float((q2 - q0) / 2.0)                  # Eq. (4a)
    mu_hat = float((q0 + q1 + q2) / 3.0 - sigma_hat)    # Eq. (4b)
    return mu_hat, sigma_hat


def run_monte_carlo_validation(
    n_mc: int = 1000,
    n_samples: int = 10_000,
    t_min_ms: float = 5.0,
    mu: float = 1.0,
    sigma: float = 1.1,
    sigma_n_ms: float = 0.4,
    seed: int = 42,
) -> dict[str, float]:
    """Evaluate estimator bias and consistency via Monte Carlo simulation (Section 5.2)."""
    rng = np.random.default_rng(seed)
    mu_hats = np.empty(n_mc)
    sigma_hats = np.empty(n_mc)

    for i in range(n_mc):
        t_run = generate_synthetic_rtt(n_samples, t_min_ms, mu, sigma, sigma_n_ms, rng)
        mu_hats[i], sigma_hats[i] = estimate_lognormal_right_branch(t_run, t_min_ms)

    mean_mu = float(mu_hats.mean())
    mean_sigma = float(sigma_hats.mean())
    return {
        "mean_mu": mean_mu,
        "rel_bias_mu_pct": (mean_mu / mu - 1.0) * 100.0,
        "mean_sigma": mean_sigma,
        "rel_bias_sigma_pct": (mean_sigma / sigma - 1.0) * 100.0,
    }


# =============================================================================
# 6. Main Execution Pipeline
# =============================================================================

def main() -> None:
    cfg = ModelConfig()
    output_dir = "output_figures"
    os.makedirs(output_dir, exist_ok=True)
    configure_radioengineering_style()

    # Step 1: Generate synthetic dataset (N = 100,000)
    rng = np.random.default_rng(cfg.seed)
    t_synth = generate_synthetic_rtt(
        n_samples=cfg.n_samples,
        t_min_ms=cfg.t_min_ms,
        mu=cfg.mu,
        sigma=cfg.sigma,
        sigma_n_ms=cfg.sigma_n_ms,
        rng=rng,
    )
    t_sorted = np.sort(t_synth)

    # Step 2: Plot Fig. 10 (synthetic histogram)
    fig10_path = plot_fig10_histogram(t_synth, output_dir=output_dir)

    # Step 3: Evaluate candidate shifts and plot Fig. 11 (R^2 over z_i in [-2, 2])
    candidate_shifts = [4.0, 4.5, 5.0, 5.5]
    fig11_path, qq_results = plot_fig11_qq_candidates(
        t_sorted=t_sorted,
        candidate_shifts=candidate_shifts,
        true_shift=cfg.t_min_ms,
        output_dir=output_dir,
    )

    print("=== Section 5.1: Iterative Q-Q Linearization Criterion (Eq. 3) ===")
    print(f"Synthetic sample: N = {cfg.n_samples:,}, T_min = {cfg.t_min_ms} ms, "
          f"mu = {cfg.mu}, sigma = {cfg.sigma}, sigma_n = {cfg.sigma_n_ms} ms\n")
    print(f"{'Candidate T_min [ms]':>22} | {'R^2 (central [-2, 2])':>22} | {'R^2 (full sample)':>18}")
    print("-" * 68)
    for r in qq_results:
        marker = "  <-- true shift (max)" if np.isclose(r["shift"], cfg.t_min_ms) else ""
        print(f"{r['shift']:>22.1f} | {r['r2_bulk']:>22.4f} | {r['r2_full']:>18.4f}{marker}")

    # Fine-grid search demonstration for Eq. (3)
    opt_shift, opt_r2 = identify_optimal_shift(t_sorted, np.arange(4.0, 5.61, 0.05))
    print(f"\nFine-grid optimal shift (step 0.05 ms): T_min* = {opt_shift:.2f} ms (R^2_bulk = {opt_r2:.4f})")

    # Step 4: Section 5.2 Monte Carlo bias validation
    print("\n=== Section 5.2: Monte Carlo Validation (N_MC = 1,000, N = 10,000) ===")
    for sigma_n in (cfg.sigma_n_ms, 0.0):
        mc = run_monte_carlo_validation(
            n_mc=1000,
            n_samples=10_000,
            t_min_ms=cfg.t_min_ms,
            mu=cfg.mu,
            sigma=cfg.sigma,
            sigma_n_ms=sigma_n,
        )
        print(
            f"sigma_n = {sigma_n:.1f} ms | "
            f"E[mu_hat] = {mc['mean_mu']:.3f} ({mc['rel_bias_mu_pct']:+.1f}%) | "
            f"E[sigma_hat] = {mc['mean_sigma']:.3f} ({mc['rel_bias_sigma_pct']:+.1f}%)"
        )

    print(f"\nSaved figures:\n  - {fig10_path}\n  - {fig11_path}")


if __name__ == "__main__":
    main()
