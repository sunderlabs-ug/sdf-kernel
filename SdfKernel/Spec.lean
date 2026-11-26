import Mathlib.Analysis.InnerProductSpace.PiL2
import Mathlib.Tactic.Linarith
import Mathlib.Topology.MetricSpace.Lipschitz

/-!
# SDF kernel specification

A small CSG language over ℝ³ and the guarantees the GPU kernel relies on.

* `Shape.lipschitz`: every shape evaluates to a 1-Lipschitz function, so its
  value never changes faster than distance.
* `cube_dist_le`: a cube of half-width `a` lies inside the ball of radius `a√3`.
* `cell_outside` / `cell_inside`: the GPU cell-culling rule. If a float
  approximation `g` of `f` is within `ε` at the cell centre and clears
  `a√3 + ε`, the sign of `f` is fixed on the whole cell (a continuum, not just
  the sampled vertices).

The error premise for the emitted scenes is checked by exact interval
arithmetic in `metal/verify_margin.py`.
-/

namespace SdfKernel

open scoped RealInnerProductSpace

abbrev P := EuclideanSpace ℝ (Fin 3)

/-- A 1-Lipschitz function moves by at most the distance. -/
theorem le_add_dist {f : P → ℝ} (hf : LipschitzWith 1 f) (x y : P) :
    f x ≤ f y + dist x y := by
  have h := hf.dist_le_mul x y
  rw [Real.dist_eq, NNReal.coe_one, one_mul] at h
  linarith [le_abs_self (f x - f y)]

inductive Shape where
  | sphere (c : P) (r : ℝ)
  | plane (n : P) (d : ℝ) (hn : ‖n‖ = 1)
  | union (a b : Shape)
  | inter (a b : Shape)
  | diff (a b : Shape)
  | offset (a : Shape) (r : ℝ)

namespace Shape

noncomputable def eval : Shape → P → ℝ
  | sphere c r, p => dist p c - r
  | plane n d _, p => ⟪n, p⟫ - d
  | union a b, p => min (a.eval p) (b.eval p)
  | inter a b, p => max (a.eval p) (b.eval p)
  | diff a b, p => max (a.eval p) (-(b.eval p))
  | offset a r, p => a.eval p - r

theorem lipschitz : ∀ s : Shape, LipschitzWith 1 s.eval
  | sphere c r => LipschitzWith.of_le_add fun p q => by
      simp only [eval]
      linarith [dist_triangle p q c]
  | plane n d hn => LipschitzWith.of_le_add fun p q => by
      simp only [eval]
      have h := real_inner_le_norm n (p - q)
      rw [inner_sub_right, hn, one_mul, ← dist_eq_norm] at h
      linarith
  | union a b => by
      simpa only [LipschitzWith, eval, max_self] using (lipschitz a).min (lipschitz b)
  | inter a b => by
      simpa only [LipschitzWith, eval, max_self] using (lipschitz a).max (lipschitz b)
  | diff a b => by
      simpa only [LipschitzWith, eval, max_self, Pi.neg_apply] using
        (lipschitz a).max (lipschitz b).neg
  | offset a r => LipschitzWith.of_le_add fun p q => by
      simp only [eval]
      linarith [le_add_dist (lipschitz a) p q]

end Shape

theorem classify_outside {f : P → ℝ} (hf : LipschitzWith 1 f) {c p : P} {h : ℝ}
    (hc : h < f c) (hp : dist p c ≤ h) : 0 < f p := by
  have := le_add_dist hf c p
  rw [dist_comm] at hp
  linarith

theorem classify_inside {f : P → ℝ} (hf : LipschitzWith 1 f) {c p : P} {h : ℝ}
    (hc : f c < -h) (hp : dist p c ≤ h) : f p < 0 := by
  have := le_add_dist hf p c
  linarith

/-- The float-aware rule: only an approximation `g` with error `≤ ε` is known. -/
theorem classify_outside_approx {f : P → ℝ} (hf : LipschitzWith 1 f) {c p : P}
    {g h ε : ℝ} (hg : |g - f c| ≤ ε) (hc : h + ε < g) (hp : dist p c ≤ h) : 0 < f p :=
  classify_outside hf (by linarith [(abs_le.mp hg).2]) hp

theorem classify_inside_approx {f : P → ℝ} (hf : LipschitzWith 1 f) {c p : P}
    {g h ε : ℝ} (hg : |g - f c| ≤ ε) (hc : g < -(h + ε)) (hp : dist p c ≤ h) : f p < 0 :=
  classify_inside hf (by linarith [(abs_le.mp hg).1]) hp

/-- A cube of half-width `a` around `c` lies in the ball of radius `a√3`. -/
theorem cube_dist_le {c p : P} {a : ℝ} (hp : ∀ i, |p i - c i| ≤ a) :
    dist p c ≤ a * Real.sqrt 3 := by
  have ha : 0 ≤ a := le_trans (abs_nonneg _) (hp 0)
  have hsq : ∀ i, dist (p i) (c i) ^ 2 ≤ a ^ 2 := fun i => by
    rw [Real.dist_eq]
    exact pow_le_pow_left₀ (abs_nonneg _) (hp i) 2
  rw [EuclideanSpace.dist_eq, Fin.sum_univ_three]
  calc Real.sqrt (dist (p 0) (c 0) ^ 2 + dist (p 1) (c 1) ^ 2 + dist (p 2) (c 2) ^ 2)
      ≤ Real.sqrt (a ^ 2 * 3) := Real.sqrt_le_sqrt (by linarith [hsq 0, hsq 1, hsq 2])
    _ = a * Real.sqrt 3 := by rw [Real.sqrt_mul (sq_nonneg a), Real.sqrt_sq ha]

/-- End-to-end cell rule used by `classify_cells` in `metal/sdf.metal`. -/
theorem cell_outside (s : Shape) {c : P} {g a ε : ℝ} (hg : |g - s.eval c| ≤ ε)
    (hc : a * Real.sqrt 3 + ε < g) {p : P} (hp : ∀ i, |p i - c i| ≤ a) : 0 < s.eval p :=
  classify_outside_approx s.lipschitz hg hc (cube_dist_le hp)

theorem cell_inside (s : Shape) {c : P} {g a ε : ℝ} (hg : |g - s.eval c| ≤ ε)
    (hc : g < -(a * Real.sqrt 3 + ε)) {p : P} (hp : ∀ i, |p i - c i| ≤ a) : s.eval p < 0 :=
  classify_inside_approx s.lipschitz hg hc (cube_dist_le hp)

/-- The integer comparison in the margin verifier implies a safe threshold. -/
theorem threshold_ge {a ε t : ℝ} (ht : 0 ≤ t - ε)
    (hsq : 3 * a ^ 2 ≤ (t - ε) ^ 2) : a * Real.sqrt 3 + ε ≤ t := by
  have hs : (Real.sqrt 3) ^ 2 = 3 := Real.sq_sqrt (by norm_num)
  have h : (a * Real.sqrt 3) ^ 2 ≤ (t - ε) ^ 2 := by
    rw [mul_pow, hs, mul_comm]
    exact hsq
  have hle : a * Real.sqrt 3 ≤ t - ε :=
    le_of_pow_le_pow_left₀ (by decide : 2 ≠ 0) ht h
  linarith

theorem cell_outside_threshold (s : Shape) {c p : P} {g a ε t : ℝ}
    (hg : |g - s.eval c| ≤ ε) (ht : 0 ≤ t - ε)
    (hsq : 3 * a ^ 2 ≤ (t - ε) ^ 2) (hc : t < g)
    (hp : ∀ i, |p i - c i| ≤ a) : 0 < s.eval p :=
  cell_outside s hg ((threshold_ge ht hsq).trans_lt hc) hp

theorem cell_inside_threshold (s : Shape) {c p : P} {g a ε t : ℝ}
    (hg : |g - s.eval c| ≤ ε) (ht : 0 ≤ t - ε)
    (hsq : 3 * a ^ 2 ≤ (t - ε) ^ 2) (hc : g < -t)
    (hp : ∀ i, |p i - c i| ≤ a) : s.eval p < 0 :=
  cell_inside s hg (hc.trans_le (neg_le_neg (threshold_ge ht hsq))) hp

end SdfKernel
