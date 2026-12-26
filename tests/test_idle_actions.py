from pathlib import Path

import numpy as np
import pytest

from ui.idle_actions import FPS, HOLDS, SIZE, STEPS, IdleActions, _PortraitFit, _image


@pytest.fixture(scope="module")
def actions():
    player = IdleActions(Path(__file__).resolve().parents[1]/"assets"/"build-a-girl")
    try:
        for clip in player.clips.values():
            clip.result(timeout=60)
        yield player
    finally:
        player.close()


@pytest.mark.parametrize("name,count", [("adjust",46), ("yawn",46), ("stretch",58)])
def test_complete_action_and_return(actions, name, count):
    frames = actions.clips[name].result()
    assert len(frames) == count
    for frame in frames:
        assert frame.size == SIZE
        alpha = np.asarray(frame)[:,:,3]
        assert np.all((alpha == 0) | (alpha == 255))
        assert not alpha[:50].any()
        assert alpha[-1].any() and alpha[160,142]
    actions.sample(0, False)
    actions.next_at = {"adjust": 100, "yawn": 100}
    if name != "stretch":
        actions.next_at[name] = 4
    assert actions.sample(5, True, name == "stretch")[1] == 0
    start = actions.started + .30
    for i in range(count):
        assert actions.sample(start+i/FPS, True)[0] is frames[i]
    end = start+(count-1)/FPS+HOLDS[name]
    for i in range(count):
        assert actions.sample(end+i/FPS, True)[0] is frames[-1-i]
    assert actions.sample(end+count/FPS+.4, True) is None


def test_portrait_stays_aligned(actions):
    fit = _PortraitFit(Path(__file__).resolve().parents[1]/"assets"/"build-a-girl")
    portrait = np.asarray(_image(fit.base))
    for name, clip in actions.clips.items():
        frames = clip.result()
        np.testing.assert_array_equal(frames[0], portrait)
        assert not np.array_equal(np.asarray(frames[-1])[260:290, 115:145],
                                  portrait[260:290, 115:145])
        for i, frame in enumerate(frames):
            pixels = np.asarray(frame)
            reference = np.asarray(_image(fit.move(fit.base, name, i/STEPS)))
            # Both hands cross the shirt during the stretch.
            visible = slice(137, 144) if name == "stretch" else slice(95, 134)
            np.testing.assert_array_equal(pixels[286:315, visible],
                                          reference[286:315, visible])
            if frame is frames[-1]:
                np.testing.assert_array_equal(pixels[286:315, 95:145],
                                              reference[286:315, 95:145])
            if name == "adjust":
                np.testing.assert_array_equal(pixels[185:207, 100:169],
                                              reference[185:207, 100:169])


def test_speech_interrupts_and_prevents_immediate_restart(actions):
    actions.next_at = {"adjust": 0, "yawn": 0}
    assert actions.sample(0, False) is None
    assert actions.sample(3, True) is None
    assert actions.sample(5, True) is not None
    assert actions.sample(6, False) is None
    assert not actions.active
    assert actions.sample(7, True) is None
