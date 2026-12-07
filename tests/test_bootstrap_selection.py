import numpy as np
import pytest

from analytics.embeddings.scripts.calculate_sentiment import pseudo_label_indices


def test_classwise_selection_keeps_neutral_and_excludes_oov():
    scores = [-.9, -.8, -.3, -.01, 0, .02, .3, .8, .9, 0]
    selected = pseudo_label_indices(scores, [True] * 9 + [False], top_percent=60)
    assert set(selected) == {0, 1, 3, 4, 7, 8}
    assert 9 not in selected


def test_selection_works_with_missing_classes_and_validates_percentage():
    assert pseudo_label_indices([.9] * 30, [True] * 30).tolist() == [0, 1]
    assert not len(pseudo_label_indices([0], [False]))
    with pytest.raises(ValueError):
        pseudo_label_indices(np.zeros(4), [True] * 4, top_percent=0)
