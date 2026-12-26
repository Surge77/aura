from __future__ import annotations

import numpy as np
import pytest

from jarvis.audio.voiceprint import SIZE, alike, average


def test_two_voices_are_as_alike_as_both_networks_say_in_the_middle() -> None:
    first, second = np.zeros(SIZE, np.float32), np.zeros(SIZE, np.float32)
    first[0] = second[0] = 3.0  # the first network: the same
    first[-1], second[-2] = 5.0, 7.0  # the second: nothing in common
    assert alike(average([first]), average([second])) == pytest.approx(0.5)
    assert alike(average([first]), average([first])) == pytest.approx(1.0)
