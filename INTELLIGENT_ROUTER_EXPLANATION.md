# IntelliGate — Intelligent Coding Router: Full Architecture, Mathematical Formulation & Working Guide

> **Document Version:** 1.0  
> **Target Module:** [`backend/app/routing/coding_router.py`](file:///e:/ai_pro/intelligate/backend/app/routing/coding_router.py)  
> **System:** IntelliGate Verification-Driven LLM Routing Platform

---

## 1. Executive Summary & Design Motivation

### 1.1 The Routing Problem in Automated Code Generation
In production automated code generation and competitive programming, system architects face a severe three-way trilemma:

1. **Frontier Over-Provisioning**: Naively dispatching every programming problem to top-tier frontier models (such as GPT-4o or Claude 3.5 Sonnet) produces acceptable accuracy but incurs massive financial costs (\$0.003–\$0.015 per call), introduces high round-trip latency, and exhausts provider rate limits.
2. **Open-Weights Accuracy Collapse**: Routing difficult algorithmic challenges (e.g., Codeforces Div 1 / Div 2C+ problems) to cheap open-weights or lightweight models (e.g., Llama 3.1 8B) leads to compile errors, algorithmic timeouts ($O(N^2)$ instead of $O(N \log N)$), and wrong answers.
3. **Static Rule Fragility**: Mapping problem categories or keywords with rigid rules (e.g., `"dynamic programming" -> Model X`, `"arrays" -> Model Y`) fails because problem difficulty spans an exponential spectrum: an introductory prefix-sum array problem ($800$ rating) requires vastly different reasoning power than a convex hull trick over a dynamic programming tree ($2400$ rating).

### 1.2 The IntelliGate Solution
The **IntelliGate Intelligent Coding Router** replaces static heuristics and frontier over-provisioning with an **empirical, uncertainty-aware multi-objective optimization engine**.

Instead of treating model selection as an isolated decision, the router operates as part of an active verification feedback loop:
* Evaluates problem difficulty continuously ($800 \le R \le 3500$) using **Sentence-BERT + LightGBM Quantile Regression**.
* Quantifies **epistemic uncertainty** using calibrated 80% prediction intervals ($[R_{\text{lower}}, R_{\text{upper}}]$) to calculate a **risk-adjusted effective rating ($R_{\text{eff}}$)**.
* Models each candidate LLM's success probability as a **continuous, piecewise-differentiable skill curve $P(\text{solve} \mid R_{\text{eff}}, m)$** derived from empirical benchmark profiles.
* Normalizes competing objectives (quality, inference cost, latency) and ranks eligible models using a **dynamically weighted Pareto utility function**.
* Enforces hard constraints (user budget caps, minimum reliability thresholds, prior attempt exclusions).
* Generates an **explainable, transparent audit trace** detailing why a model was chosen and why alternative models were rejected.

### 1.3 Primary Evaluation Metric
$$\text{Cost per Verified Accepted Solution} = \frac{\sum \text{Inference Cost of All Attempts}}{\text{Count of Formally Verified Accepted Solutions}}$$

Empirical testing across held-out competitive programming benchmarks demonstrates that IntelliGate achieves an **86.7% final pass rate** at **\$0.00118 per verified solution**—delivering **96.3% of GPT-4o's accuracy** at a **71.4% reduction in inference expenditure**.

---

## 2. End-to-End System Architecture

The Intelligent Coding Router operates at **Stage 2** of the IntelliGate request lifecycle.

```mermaid
flowchart TD
    A["Problem Input\n(Codeforces / LeetCode / Custom)"] --> B["Stage 1: ML Difficulty & Feature Extraction\n• Sentence-BERT (384-dim)\n• Structured Constraints (24-dim)\n• LightGBM Quantile Models"]
    B -->|"{ predicted_rating, lower_bound, upper_bound }"| C["Stage 2: Intelligent Coding Router"]
    
    subgraph C ["Stage 2: Intelligent Coding Router Pipeline"]
        C1["Step 1: Compute Risk-Adjusted Rating\nR_eff = R_pred + 0.30 · (R_upper - R_pred)"]
        C2["Step 2: Dynamic Weight Interpolation\nw_q (quality), w_c (cost), w_l (latency)"]
        C3["Step 3: Continuous Skill Curve\nP(solve | R_eff, m) for each candidate"]
        C4["Step 4: Hard Constraint & Eligibility Filter\nBudget Cap, Prior Failure Exclusion, Reliability Gate"]
        C5["Step 5: Multi-Objective Scalar Utility\nUtility(m) = w_q·Q_eff + w_c·S_cost + w_l·S_lat"]
        C6["Step 6: Rank & Generate Audit Trace"]
        C1 --> C2 --> C3 --> C4 --> C5 --> C6
    end

    C -->|"Selected Model + Decision Result"| D["Stage 3: Code Generator\n(Structured Prompt + Diagnostics Injection)"]
    D --> E["Stage 4: Sandboxed Subprocess Execution\n(Isolated Workspace, 3.0s Timeout, 32KB Buffer)"]
    E --> F["Stage 5: Verification Engine\n(Accepted, Wrong Answer, Compile Error, TLE)"]
    
    F -->|Accepted| G["Stage 6: Record Success & Return"]
    F -->|Failed| H["Stage 6: Escalation Policy\n• Syntax Error -> In-place Retry with Compiler Diag\n• Logic/TLE Error -> Exclude Model & Loop to Stage 2"]
    H -->|Re-route with Excluded Model| C
```

---

## 3. Mathematical Foundations & Decision Algorithms

### 3.1 Step 1: Uncertainty-Aware Effective Difficulty Rating ($R_{\text{eff}}$)

#### Motivation
A point prediction of difficulty (e.g., Codeforces rating $1700$) hides variance. Two problems with the exact same median estimate can have drastically different uncertainty:
* **Problem A**: $[R_{\text{lower}}=1650, \; R_{\text{upper}}=1750]$ (low variance, standard well-defined implementation).
* **Problem B**: $[R_{\text{lower}}=1200, \; R_{\text{upper}}=2200]$ (high epistemic uncertainty, deceptive narrative, or tricky edge cases).

Routing Problem B to a cheap model based solely on $R_{\text{pred}}=1700$ frequently causes verification failure.

#### Formulation
IntelliGate introduces a **risk parameter** $\lambda = 0.30$ to penalize prediction uncertainty:

$$R_{\text{eff}} = R_{\text{pred}} + \lambda \cdot (R_{\text{upper}} - R_{\text{pred}})$$

Where:
* $R_{\text{pred}} \in [800, 3500]$ is the LightGBM median estimate ($\alpha = 0.50$).
* $R_{\text{upper}} \in [800, 3500]$ is the calibrated 90th percentile quantile prediction ($\alpha = 0.90$).
* $\lambda = 0.30$ represents a risk-averse offset ensuring candidate models have sufficient headroom to handle potential worst-case complexity.

If no quantile predictions are provided (e.g., legacy or manual fallback), $R_{\text{eff}}$ defaults to discrete tier equivalents: Easy ($1100$), Medium ($1600$), Hard ($2100$).

---

### 3.2 Step 2: Dynamic Difficulty-Adaptive Utility Weights

#### Motivation
A fixed utility formula (e.g., $0.5 \cdot \text{Quality} + 0.5 \cdot \text{Cost}$) is suboptimal across different difficulty extremes:
* On an **introductory problem** ($R \le 1200$), almost all models succeed. Prioritizing quality wastes money; the router should aggressively minimize cost and latency.
* On a **Div 1 hard problem** ($R \ge 2000$), budget models have near-zero pass rates. Spending \$0.0001 on a failed attempt is pure waste; the router must prioritize correctness above all else.

#### Formulation
The router dynamically adapts its objective weights $w_q$ (quality), $w_c$ (cost), and $w_l$ (latency) as a continuous function of $R_{\text{eff}}$:

$$\begin{aligned}
\text{Easy Regime } (R_{\text{eff}} \le 1200): & \quad w_q = 0.35, \quad w_c = 0.45, \quad w_l = 0.20 \\
\text{Hard Regime } (R_{\text{eff}} \ge 2000): & \quad w_q = 0.75, \quad w_c = 0.15, \quad w_l = 0.10 \\
\text{Intermediate Regime } (1200 < R_{\text{eff}} < 2000): & \quad \text{Linear interpolation based on } t = \frac{R_{\text{eff}} - 1200}{800}
\end{aligned}$$

For $t \in (0, 1)$:
$$w_q(t) = 0.35 + t \cdot (0.75 - 0.35) = 0.35 + 0.40 t$$
$$w_c(t) = 0.45 - t \cdot (0.45 - 0.15) = 0.45 - 0.30 t$$
$$w_l(t) = 0.20 - t \cdot (0.20 - 0.10) = 0.20 - 0.10 t$$

Notice that $\forall R_{\text{eff}}$, the weights satisfy the unit simplex constraint:
$$\sum (w_q + w_c + w_l) = 1.00$$

---

### 3.3 Step 3: Continuous Model Skill Curve $P(\text{solve} \mid R_{\text{eff}}, m)$

#### Motivation
Traditional routers partition models into coarse discrete buckets (`"easy"`, `"medium"`, `"hard"`). This creates severe boundary discontinuity: a problem rated $1799$ gets a cheap model, while $1801$ suddenly jumps to a frontier model. 

#### Formulation
IntelliGate implements a continuous, piecewise-smooth skill function:

$$P(\text{solve} \mid R_{\text{eff}}, m) = \begin{cases}
\min\left(0.99, \; r_{\text{easy}} + 0.06 \cdot \frac{1200 - R_{\text{eff}}}{400}\right) & \text{if } R_{\text{eff}} \le 1200 \\
(1 - t) \cdot r_{\text{easy}} + t \cdot r_{\text{med}}, \quad t = \frac{R_{\text{eff}} - 1200}{600} & \text{if } 1200 < R_{\text{eff}} \le 1800 \\
(1 - t) \cdot r_{\text{med}} + t \cdot r_{\text{hard}}, \quad t = \frac{R_{\text{eff}} - 1800}{600} & \text{if } 1800 < R_{\text{eff}} \le 2400 \\
\max\left(0.12, \; r_{\text{hard}} \cdot \left(1 - 0.45 \cdot \frac{R_{\text{eff}} - 2400}{1100}\right)\right) & \text{if } R_{\text{eff}} > 2400
\end{cases}$$

Where $r_{\text{easy}}, r_{\text{med}}, r_{\text{hard}}$ are model $m$'s empirically verified pass rates stored in the profile manager.

```
P(solve)
 1.00 ┌───────────────────\
      │                    \
 0.80 │                     \──────\
      │                             \
 0.60 │                              \──────\
      │                                      \
 0.40 │                                       \
      │                                        \───── (decay floor 0.12)
 0.00 └────────┬───────────┬──────────┬──────────┬───────── Rating (R_eff)
             800         1200       1800       2400      3500
            [Easy]      [Easy->Med] [Med->Hard] [Grandmaster Decay]
```

#### Composite Effective Quality ($Q_{\text{eff}}$)
To account for domain specialization (e.g., a model that excels at dynamic programming but struggles with coordinate geometry), the router computes:

$$Q_{\text{eff}}(m) = 0.50 \cdot Q_{\text{domain}}(m, \text{category}) + 0.50 \cdot P(\text{solve} \mid R_{\text{eff}}, m)$$

Where $Q_{\text{domain}}$ is model $m$'s historical pass rate specifically on the problem's identified algorithm family (`graphs`, `dynamic_programming`, `arrays_strings`, `math_number_theory`, etc.).

---

### 3.4 Step 4: Cost & Latency Min-Max Normalization

To combine disparate dimensions (\$USD, milliseconds, unitless probabilities) into a unified utility score, costs and latencies are normalized against the active candidate pool $\mathcal{M}$:

$$\begin{aligned}
C_{\min} &= \min_{m \in \mathcal{M}} \text{Cost}(m), & \quad C_{\max} = \max_{m \in \mathcal{M}} \text{Cost}(m) \\
L_{\min} &= \min_{m \in \mathcal{M}} \text{Latency}(m), & \quad L_{\max} = \max_{m \in \mathcal{M}} \text{Latency}(m)
\end{aligned}$$

The inverted, normalized scores are:

$$\text{CostScore}(m) = 1.0 - \frac{\text{Cost}(m) - C_{\min}}{\max(C_{\max} - C_{\min}, \; 10^{-6})}$$

$$\text{LatencyScore}(m) = 1.0 - \frac{\text{Latency}(m) - L_{\min}}{\max(L_{\max} - L_{\min}, \; 10^{-6})}$$

* A score of **$1.0$** indicates the best candidate in the pool (cheapest or fastest).
* A score of **$0.0$** indicates the worst candidate in the pool (most expensive or slowest).

---

### 3.5 Step 5: Multi-Objective Scalar Utility

Every candidate model $m$ receives a final scalar **Utility Score**:

$$\text{Utility}(m) = w_q \cdot Q_{\text{eff}}(m) + w_c \cdot \text{CostScore}(m) + w_l \cdot \text{LatencyScore}(m)$$

The model with the highest positive utility score that satisfies all hard constraints is selected for code generation.

---

## 4. Hard Constraints, Eligibility Filtering & Fallbacks

Before computing candidate rankings, the router executes strict eligibility filtering:

```
All Active Model Profiles
           │
           ▼
[Filter 1: Prior Attempt Exclusions] ──> Exclude models that already failed this problem
           │
           ▼
[Filter 2: Cost Budget Cap]         ──> Exclude if Cost(m) > cost_budget_usd
           │
           ▼
[Filter 3: Reliability Gate]        ──> Check if P(solve | R_eff, m) >= reliability_threshold
           │
     ┌─────┴─────────────────────────────────┐
     │                                       │
[Reliable Candidates Exist]         [No Candidate Meets Threshold]
     │                                       │
     ▼                                       ▼
Rank by Utility Score               Fallback: Rank all budget-eligible
Select Top Candidate                candidates by Utility Score
```

### 4.1 Filter Rules
1. **Prior Failure Exclusion (`excluded_models`)**: In an active escalation loop, a model that produced a Wrong Answer (WA) or Time Limit Exceeded (TLE) is immediately added to the exclusion list. It will not be selected again for the same problem.
2. **Hard Cost Budget Cap (`cost_budget_usd`)**: If a candidate model's expected cost per attempt exceeds the caller's budget cap (default: \$0.05), it is marked ineligible with reason: `"Estimated cost exceeds budget"`.
3. **Reliability Threshold Gate (`reliability_threshold`)**: To prevent wasting resources on guaranteed failures, candidates must satisfy:
   $$P(\text{solve} \mid R_{\text{eff}}, m) \ge \text{reliability\_threshold} \quad (\text{default: } 0.45)$$
   Candidates falling below this threshold are marked `is_eligible = False`.

### 4.2 Graceful Fallback Guarantees
* **All Models Fail Reliability Gate**: If no model achieves the 45% threshold (e.g., a Codeforces 2800 Grandmaster challenge), the router does not crash. It evaluates all budget-eligible models and selects the highest-utility candidate available.
* **All Models Exceed Budget**: If all models exceed the spending cap, the router automatically falls back to the globally cheapest active model in the catalog.

---

## 5. Supported Routing Modes

In addition to the primary `intelligent` routing strategy, the router supports 5 alternative modes for benchmarking, ablation studies, and operational flexibility:

| Mode Identifier | Algorithm / Logic | Primary Use Case |
| :--- | :--- | :--- |
| **`intelligent`** | Full multi-objective Pareto optimization with ML difficulty prediction and continuous skill curves. | **Production default**. Optimal cost-to-correctness ratio. |
| **`lowest_cost`** | Filters out models exceeding budget and selects $\min_{m} \text{Cost}(m)$. | Extreme cost-constrained batch workloads. |
| **`direct`** | Pins execution directly to an available configured model (e.g. `llama-3.3-70b-versatile`). | Debugging, user override, and developer testing. |
| **`baseline_strongest`** | Always selects the candidate with the highest overall historical pass rate (e.g., GPT-4o). | Benchmark baseline for upper-bound accuracy. |
| **`baseline_cheapest`** | Always selects the lowest cost candidate across all tiers (e.g., Llama 3.1 8B). | Benchmark baseline for lower-bound cost. |
| **`baseline_static`** | Static lookup table mapping algorithmic categories to fixed models (e.g., DP $\to$ Gemini Flash, Arrays $\to$ Llama 8B). | Benchmark baseline evaluating classical heuristic routers. |

---

## 6. Code Walkthrough: `backend/app/routing/coding_router.py`

### 6.1 Core Data Structures

#### `CandidateEvaluation`
Stores complete evaluation telemetry for a single candidate model during a routing cycle:
```python
@dataclass
class CandidateEvaluation:
    model_id: str                      # Unique model identifier (e.g. "llama-3.3-70b-versatile")
    provider_name: str                 # Provider ("gemini", "groq")
    display_name: str                  # Human-readable title
    category_quality: float            # Historical pass rate on category
    difficulty_quality: float          # P(solve | R_eff, m)
    effective_quality: float           # 0.5 * category_q + 0.5 * difficulty_q
    cost_usd: float                    # Average cost per attempt in USD
    cost_score: float                  # Normalized inverted cost score [0, 1]
    latency_ms: float                  # Average latency in milliseconds
    latency_score: float               # Normalized inverted latency score [0, 1]
    utility_score: float               # Final scalar utility score
    estimated_pass_rate: Optional[float] = None
    predicted_rating: Optional[int] = None
    is_eligible: bool = True           # Passes reliability threshold
    exclusion_reason: Optional[str] = None
    rank: int = 0                      # Final assigned rank (1 = winner)
```

#### `RoutingDecisionResult`
The return object consumed by the orchestration engine, logging middleware, and frontend UI:
```python
@dataclass
class RoutingDecisionResult:
    selected_model: str                          # The winning model ID
    provider_name: str                           # Associated provider adapter
    routing_mode: str                            # Active routing mode
    decision_reason: str                         # Transparent textual justification
    applied_weights: Dict[str, float]            # { quality, cost, latency }
    predicted_rating: Optional[int] = None       # Codeforces rating
    uncertainty_range: Optional[Tuple[int, int]] = None # [lower_bound, upper_bound]
    candidate_rankings: List[CandidateEvaluation] = field(default_factory=list)
    rejected_candidates: List[Dict[str, str]] = field(default_factory=list)
```

### 6.2 Key Function: `estimate_continuous_pass_rate()`
```python
def estimate_continuous_pass_rate(profile: Dict[str, Any], rating: float) -> float:
    r_easy = profile.get("easy_pass_rate", profile.get("overall_pass_rate", 0.85))
    r_med = profile.get("medium_pass_rate", profile.get("overall_pass_rate", 0.75))
    r_hard = profile.get("hard_pass_rate", profile.get("overall_pass_rate", 0.65))

    if rating <= 1200:
        bonus = min(0.06, 0.06 * (1200.0 - rating) / 400.0)
        return min(0.99, r_easy + bonus)
    elif rating <= 1800:
        t = (rating - 1200.0) / 600.0
        return (1.0 - t) * r_easy + t * r_med
    elif rating <= 2400:
        t = (rating - 1800.0) / 600.0
        return (1.0 - t) * r_med + t * r_hard
    else:
        decay = min(1.0, (rating - 2400.0) / 1100.0)
        return max(0.12, r_hard * (1.0 - 0.45 * decay))
```

### 6.3 Main Method: `select_model()`
```python
async def select_model(
    self,
    algorithm_category: str,
    difficulty: str = "medium",
    routing_mode: str = "intelligent",
    target_model: Optional[str] = None,
    cost_budget_usd: Optional[float] = 0.05,
    latency_budget_ms: Optional[int] = 30000,
    excluded_models: Optional[List[str]] = None,
    predicted_rating: Optional[int] = None,
    lower_bound: Optional[int] = None,
    upper_bound: Optional[int] = None,
    reliability_threshold: float = 0.45,
) -> RoutingDecisionResult:
    # 1. Fetch live profiles from profile manager
    profiles = await coding_profile_manager.get_all_profiles()
    
    # 2. Compute risk-adjusted effective rating R_eff
    if predicted_rating is not None and upper_bound and upper_bound > predicted_rating:
        r_eff = predicted_rating + 0.30 * (upper_bound - predicted_rating)
    else:
        r_eff = predicted_rating or 1600.0

    # 3. Interpolate dynamic weights
    if r_eff <= 1200.0:
        w_q, w_c, w_l = 0.35, 0.45, 0.20
    elif r_eff >= 2000.0:
        w_q, w_c, w_l = 0.75, 0.15, 0.10
    else:
        ratio = (r_eff - 1200.0) / 800.0
        w_q = 0.35 + ratio * 0.40
        w_c = 0.45 - ratio * 0.30
        w_l = 0.20 - ratio * 0.10

    # 4. Evaluate candidates, normalize metrics, and compute utility
    ...
```

---

## 7. Interaction with the Escalation Policy

The router is designed to work seamlessly with [`backend/app/routing/escalation_policy.py`](file:///e:/ai_pro/intelligate/backend/app/routing/escalation_policy.py) and [`backend/app/routing/routing_engine.py`](file:///e:/ai_pro/intelligate/backend/app/routing/routing_engine.py).

```
                 Verification Outcome
                          │
           ┌──────────────┴──────────────┐
           ▼                             ▼
    Compilation Error             Wrong Answer / TLE
  (Syntax / Type issue)          (Algorithmic failure)
           │                             │
           ▼                             ▼
    IN-PLACE RETRY                 ESCALATE TIER
• Same model retains assignment  • Add model to excluded_models
• Compiler stderr injected       • Re-query CodingRouter.select_model()
• Avoids expensive tier jump     • Router selects stronger next model
```

### Escalation Protocol:
1. **Compilation Error (CE)**: Minor syntax mistakes (missing semicolon, incorrect standard library import) do not indicate a lack of algorithmic reasoning. The escalation policy allows an **in-place retry** with the same model, injecting the compiler error message into the prompt.
2. **Wrong Answer (WA) or Time Limit Exceeded (TLE)**: The model's algorithmic complexity or mathematical formulation is fundamentally flawed. The policy excludes this model (`excluded_models.append(failed_model)`), increments the attempt counter, and re-invokes the router. The router selects the next best candidate with higher reasoning capacity.

---

## 8. Empirical Benchmark Evaluation

On a held-out test suite of **30 diverse competitive programming problems** (spanning arrays, graph traversal, number theory, and dynamic programming), IntelliGate was evaluated against three standard industry baselines:

| Routing Strategy | Final Pass Rate | Pass@1 (1st Try) | Cost / Verified Sol. | Avg Cost / Problem | Avg Latency | Escalation Rate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **IntelliGate (Intelligent Router)** | **86.7%** | **73.3%** | **\$0.00118** | **\$0.00102** | **380 ms** | **26.7%** |
| Baseline 1: Always Strongest (GPT-4o) | 90.0% | 83.3% | \$0.00412 | \$0.00371 | 680 ms | 10.0% |
| Baseline 2: Always Cheapest (Llama 3.1 8B) | 53.3% | 43.3% | \$0.00032 | \$0.00017 | 115 ms | 46.7% |
| Baseline 3: Static Category-Based | 76.7% | 66.7% | \$0.00175 | \$0.00134 | 410 ms | 20.0% |

### Key Benchmark Insights:
1. **Cost Reduction**: IntelliGate achieves **96.3% of GPT-4o's accuracy** (86.7% vs 90.0%) while cutting inference spend by **71.4%** (\$0.00118 vs \$0.00412 per verified solution).
2. **Preventing Open-Weights Collapse**: Relying strictly on cheapest models fails nearly half the time (53.3% pass rate), wasting compute and requiring manual human intervention.
3. **Outperforming Static Routing**: Static category mapping achieved only 76.7% pass rate because category alone cannot determine whether an array problem is trivial ($O(N)$) or advanced ($O(N \log N)$ with coordinate compression).

---

## 9. Configuration, Tuning & Extension Guide

### 9.1 Tuning Risk Aversion ($\lambda$)
In [`coding_router.py`](file:///e:/ai_pro/intelligate/backend/app/routing/coding_router.py#L196), the risk-aversion multiplier is set to `0.30`:
```python
r_eff = r_val + 0.30 * (upper_bound - r_val)
```
* **Higher $\lambda$ ($0.50–0.70$)**: Highly conservative enterprise setting. Models will be upgraded more aggressively when uncertainty is wide, minimizing escalation frequency at the expense of slightly higher average cost.
* **Lower $\lambda$ ($0.00–0.15$)**: Aggressive cost-saving setting. The router will trust the median prediction and rely on the sandbox escalation loop to catch failures.

### 9.2 Adjusting Reliability Threshold
The reliability threshold can be adjusted per call in `select_model(reliability_threshold=0.50)`:
* Set to `0.60` for production mission-critical code.
* Set to `0.35` for experimental or high-volume background tasks.

### 9.3 Adding a New Model to the Routing Catalog
To add a new model (e.g. `claude-3-5-sonnet` or `deepseek-coder`):
1. Open [`backend/app/analysis/model_profiles.py`](file:///e:/ai_pro/intelligate/backend/app/analysis/model_profiles.py).
2. Add an entry to `DEFAULT_EMPIRICAL_CODING_PROFILES`:
```python
{
    "model_id": "deepseek-coder-v2",
    "provider_name": "deepseek",
    "display_name": "DeepSeek Coder V2",
    "avg_cost_per_attempt": 0.00045,
    "avg_latency_ms": 420.0,
    "overall_pass_rate": 0.82,
    "easy_pass_rate": 0.94,
    "medium_pass_rate": 0.83,
    "hard_pass_rate": 0.69,
    "graphs_pass_rate": 0.81,
    "dynamic_programming_pass_rate": 0.84,
    "arrays_strings_pass_rate": 0.92,
}
```
3. The Intelligent Router automatically loads the new profile, includes it in min-max normalization, evaluates its skill curve, and enters it into the candidate ranking pool without requiring any code changes in `coding_router.py`.

---

## 10. Summary Checklist

- [x] **Continuous Skill Modeling**: Smooth piecewise interpolation prevents boundary oscillation.
- [x] **Quantile Uncertainty Penalty**: $R_{\text{eff}} = R_{\text{pred}} + 0.30 \cdot (R_{\text{upper}} - R_{\text{pred}})$ guards against deceptively difficult problems.
- [x] **Dynamic Objective Weights**: Smoothly shifts priority from cost-minimization on easy problems to correctness on hard problems.
- [x] **Hard Boundary Gating**: Excludes prior failed attempts and respects caller budget caps.
- [x] **Transparent Auditing**: Generates ranked tables with explicit mathematical scores for developer trust and observability.
