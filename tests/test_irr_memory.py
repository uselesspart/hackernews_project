import gc

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from analytics.embeddings.scripts.calculate_irr import _fit_glm, fit_count_model


@pytest.mark.parametrize("family", ["poisson", "negbin"])
def test_memory_guard_preserves_coefficients_and_covariance(family):
    rng = np.random.default_rng(42)
    frame = pd.DataFrame({"a": rng.normal(size=600), "b": rng.integers(0, 2, 600)})
    mu = np.exp(1 + .2 * frame.a - .1 * frame.b)
    y = rng.negative_binomial(3, 3 / (3 + mu)).astype(float)
    design = sm.add_constant(frame, has_constant="add")
    if family == "poisson":
        expected = sm.GLM(y, design, family=sm.families.Poisson()).fit(cov_type="HC0")
        alpha = None
    else:
        fitted = sm.GLM(y, design, family=sm.families.Poisson()).fit().mu
        alpha = max(float(np.sum((y - fitted) ** 2 - y) / np.sum(fitted ** 2)), 1e-8)
        expected = sm.GLM(y, design, family=sm.families.NegativeBinomial(alpha=alpha)).fit()
    actual, actual_alpha = fit_count_model(frame, y, family)
    np.testing.assert_allclose(actual.params, expected.params, rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(actual.cov_params(), expected.cov_params(), rtol=1e-11, atol=1e-11)
    assert actual_alpha == alpha
    assert actual.converged == expected.converged


@pytest.mark.parametrize("enabled", [True, False])
def test_gc_configuration_restored_when_fit_fails(enabled):
    original_enabled, thresholds = gc.isenabled(), gc.get_threshold()

    class Failed:
        def fit(self):
            assert gc.isenabled() == enabled
            assert gc.get_threshold() == thresholds
            raise ValueError("deliberate fitting failure")

    try:
        if enabled:
            gc.enable()
        else:
            gc.disable()
        with pytest.raises(ValueError, match="deliberate"):
            _fit_glm(Failed())
        assert gc.isenabled() == enabled
        assert gc.get_threshold() == thresholds
    finally:
        gc.set_threshold(*thresholds)
        if original_enabled:
            gc.enable()
        else:
            gc.disable()
