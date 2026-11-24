import pytest

from avatar_agent import sunbird, worker


@pytest.mark.parametrize("code, expected", [("lg", "lug"), ("sw", "swa"), ("en", "eng"), ("LUG", "lug")])
def test_persona_codes_map_to_sunbird_codes(code, expected):
    assert sunbird.sunbird_language(code) == expected


def test_sunbird_models_build_sunbird_tts_and_others_go_to_livekit_inference():
    tts = worker.build_tts("sunbird/lg/Namuli")
    assert isinstance(tts, sunbird.TTS)
    assert tts.model == "sunbird-orpheus/lug/Namuli"
    assert not tts.capabilities.streaming
    assert not isinstance(worker.build_tts("cartesia/sonic-3"), sunbird.TTS)
