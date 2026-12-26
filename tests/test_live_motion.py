import sys
from unittest.mock import MagicMock

import numpy as np
import pytest

from client.audio_player import AudioPlayer
from services.beat import Detector, Loopback, pulse
from ui.rig import Motion


@pytest.mark.parametrize("rate", [24000, 44100, 48000])
def test_kicks_and_pause(rate):
    detector = Detector(rate)
    t = np.arange(rate*4) / rate
    phase = t % .5
    audio = .44*np.exp(-22*phase)*np.sin(2*np.pi*65*phase)
    audio[(t >= 1.5) & (t < 2.5)] = 0
    hits = [i/100 for i, block in enumerate(audio.reshape(-1, detector.hop))
            if detector.feed(block)]
    assert hits == pytest.approx([0, .5, 1, 2.5, 3, 3.5], abs=.03)


def test_music_nod_stays_close_to_rest_pose():
    music, rest = Motion(), Motion()
    offsets = []
    for frame in range(120):
        t = frame / 30
        nod = music.sample(t, "music", beat=pulse(t % .5))
        idle = rest.sample(t, "music")
        anchor = np.array([284., 412., 1.])
        offsets.append(((nod.matrix() - idle.matrix()) @ anchor)[1] / 2)
    assert 1 < max(offsets) < 3.6
    assert min(offsets) > -1.2


def test_reject_microphone(monkeypatch):
    audio = MagicMock()
    monkeypatch.setitem(sys.modules, "pyaudiowpatch", audio)
    api = audio.PyAudio.return_value.__enter__.return_value
    api.get_default_wasapi_loopback.return_value = {"isLoopbackDevice": False}
    listener = Loopback()
    with pytest.raises(LookupError):
        listener._read(listener.stop_event)
    api.open.assert_not_called()


def test_mouth_follows_playback():
    player = AudioPlayer()
    player._stream = object()
    player.push(np.full(480, .04, dtype="<f4").tobytes())
    assert player.mouth_level(0) == 0
    out = np.empty((480, 1), np.float32)
    player._render(out, 480, None, None)
    assert player.mouth_level(.02) > .3
    player._render(out, 480, None, None)
    assert player.mouth_level(.04) == 0


def test_eyes_lead_head_and_listening_centers_gaze():
    motion = Motion()
    motion.sample(0)
    first = motion.sample(.033, target=(2., .8))
    assert first.gaze > 1 and abs(first.x) < .1
    for i in range(2, 15):
        pose = motion.sample(i/30, target=(2., .8))
    assert pose.x > 1
    for i in range(15, 30):
        pose = motion.sample(i/30, target=(2., .8), listening=True)
    assert abs(pose.gaze) < .01 and pose.roll < -2


def test_speech_shape_changes_at_equal_volume():
    player = AudioPlayer()
    widths = []
    for frequency in [150, 2000]:
        tone = .18*np.sin(2*np.pi*frequency*np.arange(480)/24000)
        player._blocks.append(tone.astype(np.float32))
        player._render(np.empty((480, 1), np.float32), 480, None, None)
        widths.append(player.spread)
    assert widths[1] > widths[0] + .5


def test_render_gaze_and_blush():
    from pathlib import Path
    from ui.rig import Rig, Pose

    rig = Rig(Path(__file__).resolve().parents[1] / "assets" / "build-a-girl")
    pose = Pose(gaze=np.float64(2.), gaze_y=np.float64(-.7), turn=np.float64(.25))
    left = np.asarray(rig.render(0, pose, "neutral"))
    right = np.asarray(rig.render(.04, Pose(gaze=-2., turn=.25), "neutral"))
    assert np.any(left != right)
    assert np.array_equal(left[:135], right[:135])
    rig.render(.08, pose, "embarrassed")
    initial = rig.flush
    rig.render(.12, pose, "neutral")
    assert 0 < rig.flush < initial < 1


def test_visemes_follow_dac_and_skip_underruns(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr("client.audio_player.monotonic", lambda: 10.)
    player = AudioPlayer()
    player._stream = object()
    player.set_cues([(0, -1), (0, 21), (240, 2), (480, 7)])
    player.push(np.full(480, .04, dtype="<f4").tobytes())
    out = np.empty((480, 1), np.float32)
    timing = SimpleNamespace(currentTime=1., outputBufferDacTime=1.1)
    player._render(out, 480, timing, None)
    assert not player.drained
    assert player.articulation(10.03)[2] is None
    assert player.articulation(10.105)[2] == 21
    assert player.word_at == pytest.approx(10.1, abs=.0001)
    assert player.articulation(10.115)[2] == 2
    timing.outputBufferDacTime = 1.12
    player._render(out, 480, timing, None)
    assert player.articulation(10.125)[2] is None
    timing.outputBufferDacTime = 1.14
    player.push(np.full(480, .04, dtype="<f4").tobytes())
    player._render(out, 480, timing, None)
    assert player.articulation(10.145)[2] == 7
    player.stop()
    assert player.articulation(10.15) == (0., .5, None)


def test_lips_close_even_on_loud_m_and_round_on_u():
    motion = Motion()
    assert motion.sample(0, speech=.9, viseme=2).jaw > .6
    assert motion.sample(.033, speech=.9, viseme=21).jaw == 0
    assert motion.sample(.066, speech=.7, viseme=7).spread < .2
    assert motion.sample(.1, speech=.7, viseme=6).spread > .7


def test_gesture_alternation_pause_and_mood():
    from ui.rig import Gestures, Pose
    g, p = Gestures(), Pose()
    assert not g.sample(0, p, 0, "neutral")
    assert g.sample(.1, p, .1, "neutral", True) == ("right_towards",)
    assert g.sample(.4, p, .6, "neutral", True) == ("right_towards",)
    assert p.gesture > .35
    assert not g.sample(.9, p, 0, "neutral")
    assert g.sample(2., p, .5, "confused") == ("left_to_face",)


def test_mesh_anchors_neck_and_never_folds():
    from ui.mesh import GRID, HeadMesh
    from ui.rig import Pose
    mesh = HeadMesh()
    for turn in (-1, 0, 1):
        for pitch in (-.5, 1.):
            for d in (-8., 8.):
                pose = Pose(turn=turn, pitch=pitch, jaw=1., locks=(d, -d, d))
                skin, hair = mesh.coordinates(pose)
                np.testing.assert_allclose(skin[-1], GRID[-1])
                np.testing.assert_allclose(hair[0], GRID[0])
                for uv in (skin, hair):
                    dx = np.diff(uv, axis=1)
                    dy = np.diff(uv, axis=0)
                    for x, y in ((dx[:-1], dy[:,:-1]), (dx[1:], dy[:,1:])):
                        assert np.min(x[:,:,0]*y[:,:,1]-x[:,:,1]*y[:,:,0]) > 0


@pytest.mark.parametrize("turn", [-1., -.5, .5, 1.])
def test_turn_projects_chin_ears_and_hair_at_different_depths(turn):
    from ui.mesh import HeadMesh, X, Y
    from ui.rig import Pose
    mesh = HeadMesh()
    front, _ = mesh.coordinates(Pose(pitch=.6, jaw=.8))
    turned, hair = mesh.coordinates(Pose(turn=turn, pitch=.6, jaw=.8))
    # Прослеживаем исходную точку на экране, инвертируя UV строки.
    def shift(uv, x, y):
        row = round(y/11)
        return np.interp(x, uv[row,:,0], X[row])-x

    nose = shift(turned, 285, 341)
    chin = shift(turned, 285, 407)
    ear = shift(turned, 285-94*np.sign(turn), 330)
    back = shift(turned, 285+123*np.sign(turn), 308)
    # Кончик носа выступает, рот лежит между ним и подбородком.
    mouth = shift(turned, 285, 377)
    assert 23 < chin/turn < mouth/turn < nose/turn < 36
    assert 5 < (nose-chin)/turn < 9
    assert back/turn < 0 < ear/turn < nose/turn
    assert shift(hair, 285, 275)/turn > nose/turn
    # Высота на дальней стороне уменьшается, как и ширина.
    near, far = (17,24) if turn > 0 else (24,17)
    span = turned[31,:,1]-turned[27,:,1]
    assert span[near] < span[far]
    widths = [30 + shift(turned, x+15, 319)-shift(turned, x-15, 319)
              for x in (239, 331)]
    assert min(widths) > 20 and max(widths) < 35
    assert 8 < (widths[0]-widths[1])/turn < 14


def test_hair_lags_then_settles():
    from ui.mesh import Locks
    hair = Locks()
    left, right, bangs = hair.step(.04, 7.)
    assert -8 < left < right < bangs < 0
    for _ in range(60):
        offsets = hair.step(1/30, 7.)
    assert max(map(abs, offsets)) < .001


def test_gpu_matches_cpu_and_reuses_layers():
    from pathlib import Path
    from ui.rig import Rig, Pose

    assets = Path(__file__).resolve().parents[1] / "assets" / "build-a-girl"
    cpu, gpu = Rig(assets), Rig(assets)
    gpu.mesh.enable_gl()
    if gpu.mesh.gpu is None:
        pytest.skip("OpenGL 3.3 unavailable")
    try:
        for i, turn in enumerate((-1., 0., 1., 1., -.7)):
            pose = Pose(turn=turn, pitch=.42, roll=3., jaw=.6, locks=(4., -3., 1.))
            args = (i*.12, pose, "love", ("left_towards",), "very shy", True)
            ref, actual = (np.array(r.render(*args), dtype=float) for r in (cpu, gpu))
            assert gpu.mesh.gpu is not None
            # Сравниваем видимые цвета, игнорируя RGB прозрачных пикселей.
            for image in (ref, actual):
                image[image[:,:,3] == 0] = 0
            assert np.mean(abs(ref-actual)) < 4.
            if i == 0:
                layers = gpu.mesh.gpu.layers.copy()
            else:
                for key, texture in layers.items():
                    assert gpu.mesh.gpu.layers[key] is texture
    finally:
        gpu.mesh.close()


@pytest.mark.parametrize("side,sign", [("right",-1), ("left",1)])
@pytest.mark.parametrize("kind", ["towards", "to_face"])
def test_arm_frames_and_joint_continuity(side, sign, kind):
    from ui.arms import ArmRig
    from ui.rig import Pose
    rig = ArmRig()
    phases = set()
    for _ in range(22):
        sleeves, layers = rig.pose(1/30, (side+"_"+kind,), Pose(), np.eye(2, 3))
        name, palm = layers[-1]
        phases.add(int(name.split("_")[-2]))
        assert name.endswith("_palm")
        assert np.linalg.norm(palm[:,0]) == pytest.approx(1.08*np.linalg.norm(palm[:,1]))
        if len(layers) == 2:
            forearm = layers[0][1]
            sleeve = dict(sleeves)[side+"_sleeve"]
            f = rig.lift[side]
            lift = 9*f*f*(3-2*f) if kind == "to_face" else 0.
            np.testing.assert_allclose(forearm @ (165.,204.,1.),
                                       sleeve @ (282.5+sign*118,654.-lift,1.))
            np.testing.assert_allclose(palm @ (165.,216.,1.), forearm @ (165.,0.,1.))
    assert phases == set(range(8))
    for _ in range(22):
        _, layers = rig.pose(1/30, (), Pose(), np.eye(2,3))
    assert not layers


def test_switch_gesture_never_doubles_hand():
    from ui.arms import ArmRig
    from ui.rig import Pose
    rig = ArmRig()
    for goal in ["left_towards"]*20 + ["left_to_face"]*42:
        _, layers = rig.pose(1/30, (goal,), Pose(), np.eye(2,3))
        assert sum(name.endswith("_palm") for name, _ in layers) <= 1
    assert layers[-1][0] == "left_to_face_7_palm"


@pytest.mark.parametrize("kind", ["towards", "to_face"])
def test_wrist_enters_gradually_along_arc(kind):
    from ui.arms import ArmRig
    from ui.rig import Pose
    rig = ArmRig()
    points = []
    for _ in range(20):
        _, layers = rig.pose(1/30, ("left_"+kind,), Pose(), np.eye(2, 3))
        points.append(layers[-1][1] @ (165.,216.,1.))
    x, y = np.array(points).T
    assert y[0] > 690 and y[-1] < 560
    assert x.max() > max(x[0],x[-1]) + 15
    assert np.abs(np.diff(y)).max() < 23


def test_drawn_turns_and_neutral_reference():
    from pathlib import Path
    from PIL import Image
    from ui.rig import Rig, Pose
    from ui.mesh import X, pair

    path = Path(__file__).resolve().parents[1] / "assets" / "build-a-girl"
    rig = Rig(path)
    assert set(rig.portrait.cels) == set(range(-8,9))
    for angle in np.linspace(-1,1,121):
        a,b,f = pair(angle)
        assert 0 <= f <= 1
        screen = X + (1-f)*rig.mesh.offsets[a] + f*rig.mesh.offsets[b]
        assert np.diff(screen, axis=1).min() > 3
    with Image.open(path/"yuki_reference.png") as original:
        ref = np.asarray(original.convert("RGBA").resize((230,255), Image.Resampling.LANCZOS))
    rendered = np.asarray(rig.render(0, Pose(), "neutral").crop((27,65,257,320)))
    solid = ref[:,:,3]>250
    assert np.abs(ref.astype(float)-rendered)[solid].mean() < 7
    assert (rendered[:,:,3][solid] > 128).mean() > .99



def test_blink_hides_both_drawn_irises_throughout_turn():
    from pathlib import Path
    from PIL import Image
    from ui.rig import Rig, Pose

    rig = Rig(Path(__file__).resolve().parents[1] / "assets" / "build-a-girl")
    portrait = rig.portrait
    assert set(portrait.centers) == set(range(-8, 9))
    for key, centers in portrait.centers.items():
        frame = portrait.cels[key].crop((190, 240, 380, 406))
        for lids in (0, 1):
            face = rig._face("happy", Pose(turn=key/8, lids=lids), False)
            pixels = np.asarray(Image.alpha_composite(frame, face), dtype=np.int16)
            # Pink iris below the glasses rim must disappear under the lid.
            for x in centers:
                patch = pixels[76:91, round(x)-12:round(x)+12]
                r, g, b = patch[..., 0], patch[..., 1], patch[..., 2]
                visible = np.count_nonzero((r-g > 60) & (b-g > 20))
                assert (visible < 10 if lids else visible > 100), (key, x, lids)
