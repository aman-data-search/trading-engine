"""
Module: Intra-Strategy Portfolio Allocation & Margin Governance Engine (V3.4 Bare-Metal JIT Core)
File Name: portfolio_allocator.py
Role: Implements Harvey et al. (2018) Inverse-Volatility Budgeting, Overdraft Margin Governance,
      Incremental Position-Preserving Margin Scaling, Institutional Mandate Exposure Scaling,
      and Compiled Numba JIT Hierarchical Cluster Allocation (Ledoit-Wolf Shrinkage, Ward Dendrogram Cuts,
      Two-Tier Risk Budgeting, Mandate Volatility Targeting, 10% Relative Drift Hysteresis, and Margin Pre-checks).
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Passive Defensive Programming, Pure Numba/NumPy
"""
import math
from typing import Dict, List, Tuple, Any, Optional
import numpy as np
import pandas as pd
from numba import njit


# ==============================================================================
# COMPILED NUMBA JIT NUMERICAL KERNELS (BARE-METAL C-EXECUTION)
# ==============================================================================

@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _calculate_asset_volatility_jit(close_price: float, atr_value: float, vol_floor: float) -> float:
    """Calculates single asset normalized ATR volatility bound by minimum floor."""
    if close_price <= 0.0 or atr_value <= 0.0 or np.isnan(close_price) or np.isnan(atr_value):
        return vol_floor
    raw_vol = atr_value / close_price
    return max(raw_vol, vol_floor)


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _compute_inverse_vol_weights_jit(vol_array: np.ndarray, vol_floor: float, max_weight: float) -> np.ndarray:
    """
    Harvey et al. (2018) Risk Parity Inverse-Volatility Weighting with iterative concentration capping.
    Executes in pure compiled assembly over contiguous float64 memory arrays.
    """
    n_assets = len(vol_array)
    if n_assets == 0:
        return np.empty(0, dtype=np.float64)
    if n_assets == 1:
        out = np.empty(1, dtype=np.float64)
        out[0] = 1.0
        return out

    inv_vols = np.empty(n_assets, dtype=np.float64)
    total_inv_vol = 0.0

    for i in range(n_assets):
        v = max(vol_array[i], vol_floor)
        inv_v = 1.0 / v
        inv_vols[i] = inv_v
        total_inv_vol += inv_v

    weights = np.empty(n_assets, dtype=np.float64)
    if total_inv_vol <= 0.0 or np.isnan(total_inv_vol):
        equal_w = 1.0 / float(n_assets)
        weights[:] = equal_w
        return weights

    for i in range(n_assets):
        weights[i] = inv_vols[i] / total_inv_vol

    # Iterative Concentration Capping (Harvey et al., 2018 max single-asset allocation)
    max_iterations = 20
    for _ in range(max_iterations):
        excess_weight = 0.0
        capped_count = 0

        for i in range(n_assets):
            if weights[i] > max_weight:
                excess_weight += (weights[i] - max_weight)
                weights[i] = max_weight
                capped_count += 1

        if excess_weight <= 1e-12 or capped_count == 0 or capped_count == n_assets:
            break

        uncapped_count = n_assets - capped_count
        sum_uncapped = 0.0
        for i in range(n_assets):
            if weights[i] < max_weight:
                sum_uncapped += weights[i]

        if sum_uncapped > 0.0:
            for i in range(n_assets):
                if weights[i] < max_weight:
                    weights[i] += excess_weight * (weights[i] / sum_uncapped)
        else:
            redistrib = excess_weight / float(uncapped_count)
            for i in range(n_assets):
                if weights[i] < max_weight:
                    weights[i] += redistrib

    final_sum = np.sum(weights)
    if final_sum > 0.0:
        weights /= final_sum

    return weights


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _calculate_margin_scaling_jit(target_units: np.ndarray, current_prices: np.ndarray, 
                                  portfolio_equity: float, leverage: float) -> float:
    """
    Overdraft Protection Governor:
    Evaluates aggregate margin demanded across all concurrent target orders against Total Portfolio Equity.
    """
    safe_leverage = max(1.0, leverage)
    if portfolio_equity <= 0.0:
        return 0.0

    n_assets = len(target_units)
    total_margin_demanded = 0.0

    for i in range(n_assets):
        u = target_units[i]
        p = current_prices[i]
        if abs(u) > 0.0 and p > 0.0 and not np.isnan(p):
            notional = abs(u) * p
            total_margin_demanded += notional / safe_leverage

    if total_margin_demanded <= 0.0:
        return 1.0

    # 5% buffer to absorb frictional bleed and M2M spread drift without triggering micro-trims
    if total_margin_demanded > (portfolio_equity * 1.05):
        scaling_factor = portfolio_equity / total_margin_demanded
        return max(0.0, min(1.0, scaling_factor))

    return 1.0


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _apply_governor_scaling_jit(target_orders: np.ndarray, scaling_factor: float) -> np.ndarray:
    """Scales signed target unit orders proportionally when margin ceiling is breached."""
    if scaling_factor >= 1.0:
        return target_orders
    return target_orders * scaling_factor


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _apply_incremental_governor_scaling_jit(
    target_orders: np.ndarray,
    current_units: np.ndarray,
    current_prices: np.ndarray,
    portfolio_equity: float,
    leverage: float
) -> np.ndarray:
    """
    Incremental Overdraft Protection Governor:
    1. Protects existing open positions (never forces mid-trade SELL_SCALE_DOWN / BUY_SCALE_DOWN
       on an asset that is merely holding or reducing its own position).
    2. Scales down ONLY new entries or position increases (delta_units expanding exposure)
       so aggregate portfolio margin never exceeds 99.5% of portfolio_equity.
    """
    n_assets = len(target_orders)
    out_targets = np.empty(n_assets, dtype=np.float64)
    for i in range(n_assets):
        out_targets[i] = target_orders[i]

    safe_leverage = max(1.0, leverage)
    if portfolio_equity <= 0.0:
        for i in range(n_assets):
            if abs(out_targets[i]) > abs(current_units[i]):
                out_targets[i] = current_units[i]
        return out_targets

    locked_margin = 0.0
    incremental_margin = 0.0

    for i in range(n_assets):
        p = current_prices[i]
        if p <= 0.0 or np.isnan(p):
            continue
        curr_u = current_units[i]
        targ_u = out_targets[i]

        is_flip = (curr_u > 0.0 and targ_u < 0.0) or (curr_u < 0.0 and targ_u > 0.0)
        if is_flip:
            incremental_margin += (abs(targ_u) * p) / safe_leverage
        elif abs(targ_u) <= abs(curr_u) + 1e-8:
            # Holding or reducing existing position: lock its target margin
            locked_margin += (abs(targ_u) * p) / safe_leverage
        else:
            # Opening from flat or scaling up existing position
            locked_margin += (abs(curr_u) * p) / safe_leverage
            add_u = abs(targ_u) - abs(curr_u)
            incremental_margin += (add_u * p) / safe_leverage

    max_usable_margin = portfolio_equity * 0.995
    if locked_margin + incremental_margin <= max_usable_margin or incremental_margin <= 0.0:
        return out_targets

    avail_inc_margin = max(0.0, max_usable_margin - locked_margin)
    inc_scale = avail_inc_margin / incremental_margin
    inc_scale = max(0.0, min(1.0, inc_scale))

    for i in range(n_assets):
        curr_u = current_units[i]
        targ_u = out_targets[i]
        is_flip = (curr_u > 0.0 and targ_u < 0.0) or (curr_u < 0.0 and targ_u > 0.0)
        if is_flip:
            out_targets[i] = targ_u * inc_scale
        elif abs(targ_u) > abs(curr_u) + 1e-8:
            sign = 1.0 if targ_u >= 0.0 else -1.0
            scaled_abs = abs(curr_u) + (abs(targ_u) - abs(curr_u)) * inc_scale
            out_targets[i] = math.copysign(scaled_abs, sign)

    return out_targets


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _compute_differential_jit(target_units: np.ndarray, current_units: np.ndarray, tolerance: float = 1e-6) -> np.ndarray:
    """Calculates order delta units across the asset universe in pure C-contiguous arrays."""
    deltas = target_units - current_units
    for i in range(len(deltas)):
        if abs(deltas[i]) < tolerance:
            deltas[i] = 0.0
    return deltas


# ==============================================================================
# BARE-METAL COMPILED JIT KERNELS FOR STRATEGY PORTFOLIO CONSTRUCTION (SPC)
# ==============================================================================

@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _jit_ledoit_wolf_shrinkage(returns: np.ndarray, decay_factor: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Bare-metal compiled Ledoit-Wolf constant correlation shrinkage kernel.
    returns: shape (T, N) where T = observations, N = strategies.
    Returns: (shrunk_cov, shrunk_corr)
    """
    t_obs, n_strats = returns.shape
    shrunk_cov = np.eye(n_strats, dtype=np.float64) * 0.0001
    shrunk_corr = np.eye(n_strats, dtype=np.float64)

    if t_obs < 2 or n_strats == 0:
        return shrunk_cov, shrunk_corr

    if n_strats == 1:
        mean_0 = 0.0
        for t in range(t_obs):
            mean_0 += returns[t, 0]
        mean_0 /= float(t_obs)
        var_0 = 0.0
        for t in range(t_obs):
            diff = returns[t, 0] - mean_0
            var_0 += diff * diff
        var_0 = max(1e-12, var_0 / float(t_obs - 1))
        shrunk_cov[0, 0] = var_0
        shrunk_corr[0, 0] = 1.0
        return shrunk_cov, shrunk_corr

    # Calculate normalized exponential decay weights
    weights = np.empty(t_obs, dtype=np.float64)
    if 0.0 < decay_factor < 1.0:
        sum_w = 0.0
        for t in range(t_obs):
            w_val = decay_factor ** float(t_obs - 1 - t)
            weights[t] = w_val
            sum_w += w_val
        for t in range(t_obs):
            weights[t] /= sum_w
    else:
        weights[:] = 1.0 / float(t_obs)

    # Weighted mean
    means = np.zeros(n_strats, dtype=np.float64)
    for j in range(n_strats):
        m_val = 0.0
        for t in range(t_obs):
            m_val += returns[t, j] * weights[t]
        means[j] = m_val

    # Centered returns
    xc = np.empty((t_obs, n_strats), dtype=np.float64)
    for t in range(t_obs):
        for j in range(n_strats):
            xc[t, j] = returns[t, j] - means[j]

    # Sample covariance S
    sample_cov = np.zeros((n_strats, n_strats), dtype=np.float64)
    for i in range(n_strats):
        for j in range(i, n_strats):
            c_val = 0.0
            for t in range(t_obs):
                c_val += weights[t] * xc[t, i] * xc[t, j]
            sample_cov[i, j] = c_val
            sample_cov[j, i] = c_val

    # Variances and sample correlation
    var = np.empty(n_strats, dtype=np.float64)
    sqrt_var = np.empty(n_strats, dtype=np.float64)
    for i in range(n_strats):
        v = max(1e-12, sample_cov[i, i])
        var[i] = v
        sqrt_var[i] = math.sqrt(v)

    sample_corr = np.zeros((n_strats, n_strats), dtype=np.float64)
    sum_off_diag = 0.0
    for i in range(n_strats):
        sample_corr[i, i] = 1.0
        for j in range(i + 1, n_strats):
            denom = sqrt_var[i] * sqrt_var[j]
            r = sample_cov[i, j] / denom if denom > 0.0 else 0.0
            if r > 1.0:
                r = 1.0
            elif r < -1.0:
                r = -1.0
            sample_corr[i, j] = r
            sample_corr[j, i] = r
            sum_off_diag += 2.0 * r

    avg_corr = sum_off_diag / float(n_strats * (n_strats - 1))
    if avg_corr > 0.999:
        avg_corr = 0.999
    elif avg_corr < -0.999:
        avg_corr = -0.999

    # Structured constant correlation target prior F
    prior = np.zeros((n_strats, n_strats), dtype=np.float64)
    for i in range(n_strats):
        prior[i, i] = var[i]
        for j in range(i + 1, n_strats):
            p_val = avg_corr * sqrt_var[i] * sqrt_var[j]
            prior[i, j] = p_val
            prior[j, i] = p_val

    # Effective sample size
    sum_w_sq = 0.0
    for t in range(t_obs):
        sum_w_sq += weights[t] * weights[t]
    t_eff = 1.0 / sum_w_sq if sum_w_sq > 0.0 else float(t_obs)

    # Optimal shrinkage intensity derivation
    y = np.empty((t_obs, n_strats), dtype=np.float64)
    for t in range(t_obs):
        for j in range(n_strats):
            y[t, j] = xc[t, j] * xc[t, j]

    phi = 0.0
    for i in range(n_strats):
        for j in range(n_strats):
            phi_ij = 0.0
            for t in range(t_obs):
                phi_ij += weights[t] * y[t, i] * y[t, j]
            phi_ij -= sample_cov[i, j] * sample_cov[i, j]
            phi += phi_ij

    rho = 0.0
    for i in range(n_strats):
        phi_ii = 0.0
        for t in range(t_obs):
            phi_ii += weights[t] * y[t, i] * y[t, i]
        phi_ii -= sample_cov[i, i] * sample_cov[i, i]
        rho += phi_ii

        for j in range(n_strats):
            if i != j:
                theta_ij = 0.0
                for t in range(t_obs):
                    theta_ij += weights[t] * (xc[t, i] ** 3) * xc[t, j]
                theta_ij -= var[i] * sample_cov[i, j]
                denom = sqrt_var[i] * sqrt_var[j]
                if denom > 0.0:
                    rho += avg_corr * (theta_ij / denom)

    gamma = 0.0
    for i in range(n_strats):
        for j in range(n_strats):
            diff = sample_cov[i, j] - prior[i, j]
            gamma += diff * diff

    shrinkage = 0.0
    if gamma > 1e-12:
        kappa = (phi - rho) / gamma
        shrinkage = max(0.0, min(1.0, kappa / t_eff))

    # Construct final shrunk covariance and correlation
    for i in range(n_strats):
        for j in range(n_strats):
            shrunk_cov[i, j] = (shrinkage * prior[i, j]) + ((1.0 - shrinkage) * sample_cov[i, j])

    # Ensure symmetric positive semi-definiteness
    for i in range(n_strats):
        for j in range(i + 1, n_strats):
            sym_v = (shrunk_cov[i, j] + shrunk_cov[j, i]) * 0.5
            shrunk_cov[i, j] = sym_v
            shrunk_cov[j, i] = sym_v

    for i in range(n_strats):
        v_i = max(1e-12, shrunk_cov[i, i])
        sqrt_var[i] = math.sqrt(v_i)

    for i in range(n_strats):
        shrunk_corr[i, i] = 1.0
        for j in range(i + 1, n_strats):
            denom = sqrt_var[i] * sqrt_var[j]
            r = shrunk_cov[i, j] / denom if denom > 0.0 else 0.0
            if r > 1.0:
                r = 1.0
            elif r < -1.0:
                r = -1.0
            shrunk_corr[i, j] = r
            shrunk_corr[j, i] = r

    return shrunk_cov, shrunk_corr


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _jit_ward_clustering(dist_matrix: np.ndarray, distance_cut: float) -> Tuple[np.ndarray, int]:
    """
    Compiled Agglomerative Hierarchical Clustering via Ward's Minimum Variance Criterion.
    dist_matrix: shape (N, N) Euclidean distances: d_ij = sqrt((1 - rho_ij) / 2).
    Returns: (cluster_labels, num_clusters) where cluster_labels is of shape (N,)
    """
    n = dist_matrix.shape[0]
    labels = np.zeros(n, dtype=np.int64)
    if n <= 1:
        return labels, 1

    # Active cluster tracking
    is_active = np.ones(n, dtype=np.bool_)
    sizes = np.ones(n, dtype=np.float64)
    cluster_members = np.zeros((n, n), dtype=np.bool_)
    for i in range(n):
        cluster_members[i, i] = True

    # Squared distance matrix
    d_sq = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        for j in range(n):
            d_sq[i, j] = dist_matrix[i, j] * dist_matrix[i, j]

    num_active = n

    while num_active > 1:
        min_d2 = 1e18
        best_u = -1
        best_v = -1

        for i in range(n):
            if not is_active[i]:
                continue
            for j in range(i + 1, n):
                if not is_active[j]:
                    continue
                if d_sq[i, j] < min_d2:
                    min_d2 = d_sq[i, j]
                    best_u = i
                    best_v = j

        if best_u == -1 or best_v == -1:
            break

        curr_dist = math.sqrt(max(0.0, min_d2))
        if curr_dist > distance_cut:
            break

        # Lance-Williams Ward update: merge v into u, deactivate v
        n_u = sizes[best_u]
        n_v = sizes[best_v]
        n_w = n_u + n_v

        for k in range(n):
            if is_active[k] and k != best_u and k != best_v:
                n_k = sizes[k]
                d_uk2 = d_sq[best_u, k]
                d_vk2 = d_sq[best_v, k]
                denom = n_w + n_k
                d_wk2 = (((n_u + n_k) * d_uk2) + ((n_v + n_k) * d_vk2) - (n_k * min_d2)) / denom if denom > 0.0 else 0.0
                d_sq[best_u, k] = max(0.0, d_wk2)
                d_sq[k, best_u] = d_sq[best_u, k]

        for m in range(n):
            if cluster_members[best_v, m]:
                cluster_members[best_u, m] = True

        sizes[best_u] = n_w
        is_active[best_v] = False
        num_active -= 1

    # Assign sequential cluster IDs (0 to num_clusters - 1)
    cluster_count = 0
    for i in range(n):
        if is_active[i]:
            for m in range(n):
                if cluster_members[i, m]:
                    labels[m] = cluster_count
            cluster_count += 1

    return labels, cluster_count


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _jit_two_tier_risk_budget(cluster_labels: np.ndarray, num_clusters: int, annual_vols: np.ndarray) -> np.ndarray:
    """
    Tier 1 (Equal Cluster Risk: W_k = 1/K) + Tier 2 (Intra-Cluster Inverse-Vol Sizing).
    Returns unscaled strategy weights: shape (N,) summing to 1.0.
    """
    n = len(annual_vols)
    weights = np.zeros(n, dtype=np.float64)
    if num_clusters <= 0 or n == 0:
        return weights

    w_per_cluster = 1.0 / float(num_clusters)

    for k in range(num_clusters):
        # Calculate sum of inverse volatilities within cluster k
        sum_inv_vol = 0.0
        count_k = 0
        for i in range(n):
            if cluster_labels[i] == k:
                v = max(1e-6, annual_vols[i])
                sum_inv_vol += 1.0 / v
                count_k += 1

        if count_k > 0:
            for i in range(n):
                if cluster_labels[i] == k:
                    if sum_inv_vol > 0.0:
                        v = max(1e-6, annual_vols[i])
                        intra_w = (1.0 / v) / sum_inv_vol
                    else:
                        intra_w = 1.0 / float(count_k)
                    weights[i] = w_per_cluster * intra_w

    w_sum = np.sum(weights)
    if w_sum > 0.0:
        weights /= w_sum

    return weights


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _jit_dynamic_leverage(weights: np.ndarray, 
                          shrunk_cov: np.ndarray, 
                          target_annual_vol: float,
                          max_leverage: float,
                          periods_per_year: float,
                          cooling_buffer: np.ndarray,
                          cooling_count: int,
                          vol_spike_threshold: float,
                          prev_vol: float) -> Tuple[float, float, float, bool]:
    """
    Computes dynamic portfolio leverage M = min(sigma_target / sigma_p, L_max)
    with an asymmetric volatility governor.
    Returns: (leverage_M, annualized_basket_vol, effective_vol, is_spike)
    """
    # Daily portfolio variance: w^T * Sigma * w
    daily_var = 0.0
    n = len(weights)
    for i in range(n):
        for j in range(n):
            daily_var += weights[i] * shrunk_cov[i, j] * weights[j]

    annualized_basket_vol = math.sqrt(max(1e-12, daily_var * periods_per_year))

    is_spike = False
    if prev_vol > 0.0:
        vol_jump = (annualized_basket_vol - prev_vol) / prev_vol
        if vol_jump >= vol_spike_threshold:
            is_spike = True

    # Compute cooling window average
    cooling_mean = annualized_basket_vol
    if cooling_count > 0:
        s_c = 0.0
        for k in range(cooling_count):
            s_c += cooling_buffer[k]
        cooling_mean = s_c / float(cooling_count)

    effective_vol = annualized_basket_vol if is_spike else max(annualized_basket_vol, cooling_mean)

    leverage_m = 1.0
    if effective_vol > 1e-6:
        raw_m = target_annual_vol / effective_vol
        leverage_m = max(0.0, min(raw_m, max_leverage))

    return leverage_m, annualized_basket_vol, effective_vol, is_spike


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _jit_spc_allocate_master(
    returns_matrix: np.ndarray,
    decay_factor: float,
    distance_cut: float,
    target_annual_vol: float,
    max_portfolio_leverage: float,
    drift_threshold: float,
    vol_spike_threshold: float,
    periods_per_year: float,
    account_equity: float,
    current_exposures: np.ndarray,
    cooling_buffer: np.ndarray,
    cooling_count: int,
    prev_basket_vol: float,
    out_target_budgets: np.ndarray,
    out_unscaled_weights: np.ndarray,
    out_cluster_labels: np.ndarray
) -> Tuple[bool, float, float, float]:
    """
    Master Bare-Metal JIT Allocator Pipeline:
    Executes Covariance Shrinkage, Ward Dendrogram Cuts, Two-Tier Weighting,
    Volatility Targeting, and 10% Relative Drift Hysteresis Evaluation.
    
    CRITICAL CONTRACT:
    out_target_budgets[i] = Account_Equity * leverage_m * weights[i]
    These values already embody portfolio leverage multiplier M. Downstream
    consumers must NOT multiply these budgets by leverage a second time.
    
    Returns: (rebalance_triggered, leverage_M, annualized_basket_vol, effective_vol)
    """
    t_obs, n_strats = returns_matrix.shape
    if n_strats == 0 or t_obs < 2 or account_equity <= 0.0:
        if n_strats > 0:
            equal_b = account_equity / float(n_strats)
            out_target_budgets[:] = equal_b
            out_unscaled_weights[:] = 1.0 / float(n_strats)
            out_cluster_labels[:] = 0
        return True, 1.0, target_annual_vol, target_annual_vol

    # 1. Ledoit-Wolf Shrinkage
    shrunk_cov, shrunk_corr = _jit_ledoit_wolf_shrinkage(returns_matrix, decay_factor)

    # 2. Pairwise Metric Distance Transform: d = sqrt((1 - rho) / 2)
    dist_mat = np.zeros((n_strats, n_strats), dtype=np.float64)
    for i in range(n_strats):
        for j in range(i + 1, n_strats):
            d_val = math.sqrt(max(0.0, (1.0 - shrunk_corr[i, j]) * 0.5))
            dist_mat[i, j] = d_val
            dist_mat[j, i] = d_val

    # 3. Ward Agglomerative Clustering
    labels, num_clusters = _jit_ward_clustering(dist_mat, distance_cut)
    out_cluster_labels[:] = labels

    # 4. Two-Tier Risk Budgeting
    annual_vols = np.empty(n_strats, dtype=np.float64)
    for i in range(n_strats):
        annual_vols[i] = math.sqrt(max(1e-12, shrunk_cov[i, i] * periods_per_year))

    weights = _jit_two_tier_risk_budget(labels, num_clusters, annual_vols)
    out_unscaled_weights[:] = weights

    # 5. Portfolio Volatility Targeting & Asymmetric Governor
    leverage_m, basket_vol, eff_vol, is_spike = _jit_dynamic_leverage(
        weights, shrunk_cov, target_annual_vol, max_portfolio_leverage,
        periods_per_year, cooling_buffer, cooling_count, vol_spike_threshold, prev_basket_vol
    )

    # 6. Establish Strategy Dollar Budgets: B_i = Account Equity * M * w_i (Fully Leveraged Target)
    for i in range(n_strats):
        out_target_budgets[i] = account_equity * leverage_m * weights[i]

    # 7. Evaluate 10% Relative Drift Band: Drift_i = |E_i - B_i| / B_i
    rebalance_triggered = is_spike
    for i in range(n_strats):
        b_i = out_target_budgets[i]
        e_i = abs(current_exposures[i])
        drift = 0.0
        if b_i > 1e-4:
            drift = abs(e_i - b_i) / b_i
        elif e_i > 1e-4:
            drift = 1.0

        if drift > drift_threshold:
            rebalance_triggered = True

    return rebalance_triggered, leverage_m, basket_vol, eff_vol


# ==============================================================================
# HIGH-LEVEL PYTHON COMPATIBILITY WRAPPERS (MT5 & BACKTEST COMPLIANT)
# ==============================================================================

class InverseVolatilityBudgeter:
    """
    Allocates intra-strategy capital budgets across target assets using risk-parity inverse volatility
    with Harvey et al. (2018) safeguards (volatility floor and concentration capping) and optional
    institutional mandate exposure scaling (Tier 1: 0.50x, Tier 2: 1.00x, Tier 3: 1.50x).
    """
    def __init__(self, vol_floor: float = 0.05, max_weight: float = 0.50, lookback_window: int = 21,
                 exposure_scale_factor: float = 1.0):
        self.vol_floor = float(vol_floor)
        self.max_weight = float(max_weight)
        self.lookback_window = int(lookback_window)
        self.exposure_scale_factor = float(exposure_scale_factor)

    def calculate_asset_volatility(self, close_price: float, atr_value: float) -> float:
        return _calculate_asset_volatility_jit(float(close_price), float(atr_value), self.vol_floor)

    def compute_allocation_weights(self, asset_volatilities: Dict[str, float]) -> Dict[str, float]:
        if not asset_volatilities:
            return {}

        symbols = list(asset_volatilities.keys())
        vol_array = np.array([asset_volatilities[s] for s in symbols], dtype=np.float64)
        weights_array = _compute_inverse_vol_weights_jit(vol_array, self.vol_floor, self.max_weight)

        return {symbols[i]: float(weights_array[i]) for i in range(len(symbols))}

    def compute_allocation_weights_array(self, vol_array: np.ndarray) -> np.ndarray:
        """Zero-overhead array dispatch for high-speed simulation kernels."""
        return _compute_inverse_vol_weights_jit(vol_array, self.vol_floor, self.max_weight)

    def allocate_budgets(self, total_equity: float, leverage: float, asset_volatilities: Dict[str, float],
                         exposure_scale_factor: Optional[float] = None) -> Dict[str, float]:
        if total_equity <= 0.0:
            return {s: 0.0 for s in asset_volatilities.keys()}

        scale = float(exposure_scale_factor) if exposure_scale_factor is not None else self.exposure_scale_factor
        weights = self.compute_allocation_weights(asset_volatilities)
        effective_capital = float(total_equity) * max(1.0, float(leverage)) * max(0.0, scale)
        return {symbol: weights[symbol] * effective_capital for symbol in weights}

    def allocate_budgets_array(self, total_equity: float, leverage: float, vol_array: np.ndarray,
                               exposure_scale_factor: Optional[float] = None) -> np.ndarray:
        """Zero-overhead budget array allocation for JIT simulation kernels."""
        if total_equity <= 0.0:
            return np.zeros(len(vol_array), dtype=np.float64)
        scale = float(exposure_scale_factor) if exposure_scale_factor is not None else self.exposure_scale_factor
        weights = _compute_inverse_vol_weights_jit(vol_array, self.vol_floor, self.max_weight)
        effective_capital = float(total_equity) * max(1.0, float(leverage)) * max(0.0, scale)
        return weights * effective_capital


class PortfolioGovernor:
    """
    Prevents margin overdrafts by evaluating aggregate margin demanded across all concurrent
    strategy target units against Total Portfolio Equity.
    """
    @staticmethod
    def calculate_margin_scaling(target_orders: Dict[str, float], current_prices: Dict[str, float],
                                 portfolio_equity: float, leverage: float) -> float:
        symbols = [s for s in target_orders.keys() if s in current_prices]
        if not symbols:
            return 1.0

        targets = np.array([target_orders[s] for s in symbols], dtype=np.float64)
        prices = np.array([current_prices[s] for s in symbols], dtype=np.float64)

        return _calculate_margin_scaling_jit(targets, prices, float(portfolio_equity), float(leverage))

    @staticmethod
    def calculate_margin_scaling_array(target_orders: np.ndarray, current_prices: np.ndarray,
                                       portfolio_equity: float, leverage: float) -> float:
        """Zero-overhead array dispatch for JIT simulation kernels."""
        return _calculate_margin_scaling_jit(target_orders, current_prices, float(portfolio_equity), float(leverage))

    @staticmethod
    def apply_governor_scaling(target_orders: Dict[str, float], scaling_factor: float) -> Dict[str, float]:
        if scaling_factor >= 1.0:
            return target_orders
        return {symbol: units * scaling_factor for symbol, units in target_orders.items()}

    @staticmethod
    def apply_governor_scaling_array(target_orders: np.ndarray, scaling_factor: float) -> np.ndarray:
        """Zero-overhead array dispatch for JIT simulation kernels."""
        return _apply_governor_scaling_jit(target_orders, float(scaling_factor))

    @staticmethod
    def apply_incremental_governor_scaling(target_orders: Dict[str, float], current_positions: Dict[str, Any],
                                           current_prices: Dict[str, float], portfolio_equity: float,
                                           leverage: float) -> Dict[str, float]:
        """
        Python wrapper for Incremental Overdraft Protection Governor:
        Locks existing open/reducing positions and scales only incremental exposure additions.
        """
        symbols = [s for s in target_orders.keys() if s in current_prices]
        if not symbols:
            return dict(target_orders)

        targets = np.array([float(target_orders[s]) for s in symbols], dtype=np.float64)
        curr_units_list = []
        for s in symbols:
            pos_entry = current_positions.get(s, 0.0)
            if isinstance(pos_entry, dict):
                curr_units_list.append(float(pos_entry.get('units', 0.0)))
            else:
                curr_units_list.append(float(pos_entry))
        curr_units = np.array(curr_units_list, dtype=np.float64)
        prices = np.array([float(current_prices[s]) for s in symbols], dtype=np.float64)

        scaled_arr = _apply_incremental_governor_scaling_jit(
            targets, curr_units, prices, float(portfolio_equity), float(leverage)
        )

        out = dict(target_orders)
        for i, s in enumerate(symbols):
            out[s] = float(scaled_arr[i])
        return out


class DifferentialResolver:
    """
    Calculates order differentials: Delta Units_i = Target Units_i - Current Units_i
    Translates continuous target positioning into discrete order execution instructions.
    """
    @staticmethod
    def compute_differential(symbol: str, target_units: float, current_units: float, tolerance: float = 1e-6) -> Dict[str, Any]:
        delta = float(target_units - current_units)

        if abs(delta) < tolerance:
            return {
                "symbol": symbol,
                "target_units": target_units,
                "current_units": current_units,
                "delta_units": 0.0,
                "action": "HOLD",
                "is_trade": False
            }

        action = "BUY" if delta > 0.0 else "SELL"
        return {
            "symbol": symbol,
            "target_units": target_units,
            "current_units": current_units,
            "delta_units": delta,
            "action": action,
            "is_trade": True
        }

    @staticmethod
    def compute_differential_array(target_units: np.ndarray, current_units: np.ndarray, tolerance: float = 1e-6) -> np.ndarray:
        """Zero-overhead array differential dispatch for JIT simulation kernels."""
        return _compute_differential_jit(target_units, current_units, tolerance)


# ==============================================================================
# HIGH-LEVEL PYTHON SPC WRAPPER (FALLBACK & LIVE AUDITING)
# ==============================================================================

class HierarchicalClusterAllocator:
    """
    High-Level Python Wrapper for Two-Tier Hierarchical Risk & Correlation Clustering.
    Delegates numerical operations to compiled Numba JIT kernels with optional mandate parameter overrides.
    """
    def __init__(self, 
                 lookback_days: int = 60,
                 decay_factor: float = 0.94,
                 distance_cut: float = 0.50,
                 target_annual_vol: float = 0.35,
                 max_portfolio_leverage: float = 2.0,
                 drift_threshold: float = 0.10,
                 vol_spike_delever_pct: float = 0.20,
                 relever_cooling_days: int = 5,
                 margin_cap_pct: float = 1.00,
                 dust_threshold_usd: float = 500.0,
                 exposure_scale_factor: float = 1.0):
        
        self.lookback_days = int(lookback_days)
        self.decay_factor = float(decay_factor)
        self.distance_cut = float(distance_cut)
        self.target_annual_vol = float(target_annual_vol)
        self.max_portfolio_leverage = float(max_portfolio_leverage)
        self.drift_threshold = float(drift_threshold)
        self.vol_spike_delever_pct = float(vol_spike_delever_pct)
        self.relever_cooling_days = max(1, int(relever_cooling_days))
        self.margin_cap_pct = float(margin_cap_pct)
        self.dust_threshold_usd = float(dust_threshold_usd)
        self.exposure_scale_factor = float(exposure_scale_factor)

        # Pre-allocated cooling buffer for JIT execution
        self.cooling_buffer = np.zeros(max(10, self.relever_cooling_days), dtype=np.float64)
        self.cooling_count = 0
        self.prev_basket_vol = 0.0

    def ledoit_wolf_shrinkage(self, returns: np.ndarray, decay_factor: float = 0.94) -> Tuple[np.ndarray, np.ndarray, float]:
        cov, corr = _jit_ledoit_wolf_shrinkage(np.ascontiguousarray(returns, dtype=np.float64), decay_factor)
        return cov, corr, 0.0

    def calculate_margin_gate_scaling(self, 
                                      target_asset_notionals: Dict[str, float], 
                                      account_equity: float, 
                                      default_margin_rate: float = 1.0) -> float:
        """
        Enforces that aggregate initial margin required across all netted asset positions
        does not exceed margin_cap_pct of total account equity.
        """
        if account_equity <= 0.0:
            return 0.0

        total_margin_demanded = 0.0
        for symbol, notional in target_asset_notionals.items():
            total_margin_demanded += abs(notional) * default_margin_rate

        max_allowable_margin = account_equity * self.margin_cap_pct
        if total_margin_demanded > max_allowable_margin and total_margin_demanded > 0.0:
            return max_allowable_margin / total_margin_demanded

        return 1.0

    def allocate_portfolio_strategy_budgets(
        self,
        strategy_ids: List[str],
        returns_history_matrix: np.ndarray,
        current_exposures: Dict[str, float],
        account_equity: float,
        periods_per_year: float = 252.0,
        mandate_target_annual_vol: Optional[float] = None,
        mandate_exposure_scale: Optional[float] = None
    ) -> Dict[str, Any]:
        n_strats = len(strategy_ids)
        out_budgets = np.zeros(n_strats, dtype=np.float64)
        out_weights = np.zeros(n_strats, dtype=np.float64)
        out_labels = np.zeros(n_strats, dtype=np.int64)
        
        curr_exp_arr = np.array([current_exposures.get(s_id, 0.0) for s_id in strategy_ids], dtype=np.float64)
        ret_mat = np.ascontiguousarray(returns_history_matrix, dtype=np.float64)

        t_vol = float(mandate_target_annual_vol) if mandate_target_annual_vol is not None and mandate_target_annual_vol > 0.0 else self.target_annual_vol
        scale_factor = float(mandate_exposure_scale) if mandate_exposure_scale is not None and mandate_exposure_scale > 0.0 else self.exposure_scale_factor
        effective_equity = float(account_equity) * scale_factor

        rebal_trig, lev_m, b_vol, eff_vol = _jit_spc_allocate_master(
            returns_matrix=ret_mat,
            decay_factor=self.decay_factor,
            distance_cut=self.distance_cut,
            target_annual_vol=t_vol,
            max_portfolio_leverage=self.max_portfolio_leverage,
            drift_threshold=self.drift_threshold,
            vol_spike_threshold=self.vol_spike_delever_pct,
            periods_per_year=periods_per_year,
            account_equity=effective_equity,
            current_exposures=curr_exp_arr,
            cooling_buffer=self.cooling_buffer,
            cooling_count=self.cooling_count,
            prev_basket_vol=self.prev_basket_vol,
            out_target_budgets=out_budgets,
            out_unscaled_weights=out_weights,
            out_cluster_labels=out_labels
        )

        # Update cooling buffer identically to compiled kernel
        buf_len = len(self.cooling_buffer)
        if self.cooling_count < buf_len:
            self.cooling_buffer[self.cooling_count] = b_vol
            self.cooling_count += 1
        else:
            self.cooling_buffer[:-1] = self.cooling_buffer[1:]
            self.cooling_buffer[-1] = b_vol

        self.prev_basket_vol = b_vol

        # Group strategy IDs into named clusters
        cluster_map: Dict[int, List[str]] = {}
        for i, s_id in enumerate(strategy_ids):
            lbl = int(out_labels[i])
            if lbl not in cluster_map:
                cluster_map[lbl] = []
            cluster_map[lbl].append(s_id)

        target_budgets = {strategy_ids[i]: float(out_budgets[i]) for i in range(n_strats)}
        unscaled_weights = {strategy_ids[i]: float(out_weights[i]) for i in range(n_strats)}

        return {
            "target_budgets": target_budgets,
            "unscaled_weights": unscaled_weights,
            "dynamic_leverage": float(lev_m),
            "basket_vol": float(b_vol),
            "rebalance_triggered": bool(rebal_trig),
            "clusters": list(cluster_map.values())
        }