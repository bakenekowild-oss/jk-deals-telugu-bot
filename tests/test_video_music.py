import os, sys, wave
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from video import make_video as mv

def test_music_default_on_low_and_ducked():
    assert mv.MUSIC_ENABLED is True
    assert mv.MUSIC_VOLUME_DB == -22
    f = ";".join(mv.audio_filters(5, 6, 1.0, 10.0))
    assert "volume=-22.0dB" in f
    assert "sidechaincompress" in f
    assert "[voice][ducked]amix" in f

def test_generated_music_is_original_wav(tmp_path):
    out = str(tmp_path / "music.wav")
    mv.make_background_music(out, seconds=2.0)
    with wave.open(out) as w:
        assert w.getnchannels() == 2
        assert abs(w.getnframes() / w.getframerate() - 2.0) < 0.01
        assert w.getnframes() > 0

def test_voice_only_fallback_filter():
    f = ";".join(mv.audio_filters(3, None, 1.0, 10.0))
    assert "sidechaincompress" not in f and "[aout]" in f
