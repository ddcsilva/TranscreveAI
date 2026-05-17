from app.settings.profiles import Profile, all_profiles, get_profile


def test_balanced_is_local_distil_v3():
    cfg = get_profile(Profile.BALANCED)
    assert cfg.provider == "local"
    assert cfg.model == "distil-large-v3"
    assert cfg.compute_type == "float16"
    assert cfg.allow_cloud is False
    assert 0.5 <= cfg.chunk_seconds <= 3.0


def test_ultra_realtime_is_deepgram_with_optin():
    cfg = get_profile(Profile.ULTRA_REALTIME)
    assert cfg.provider == "deepgram"
    assert cfg.allow_cloud is True


def test_economy_uses_int8_variant():
    cfg = get_profile(Profile.ECONOMY)
    assert cfg.compute_type in ("int8", "int8_float16")
    assert cfg.allow_cloud is False


def test_offline_safe_blocks_cloud():
    cfg = get_profile(Profile.OFFLINE_SAFE)
    assert cfg.allow_cloud is False
    assert cfg.provider == "local"


def test_all_profiles_have_unique_keys():
    profiles = all_profiles()
    keys = [p.profile for p in profiles]
    assert len(keys) == len(set(keys))
    assert len(keys) == 5


def test_get_profile_accepts_string():
    cfg = get_profile("balanced")
    assert cfg.profile is Profile.BALANCED
