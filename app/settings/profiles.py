"""Perfis operacionais do TranscreveAi.

Cada perfil resolve para um conjunto de parametros (provider, modelo, compute_type, janela)
para evitar que a UI precise expor todos os botoes possiveis de uma vez.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class Profile(StrEnum):
    ECONOMY = "economy"
    BALANCED = "balanced"
    ULTRA_REALTIME = "ultra_realtime"
    PREMIUM_ACCURACY = "premium_accuracy"
    OFFLINE_SAFE = "offline_safe"


ProviderKind = Literal["local", "deepgram", "groq"]


@dataclass(frozen=True, slots=True)
class ProfileConfig:
    """Configuracao derivada de um perfil."""

    profile: Profile
    provider: ProviderKind
    model: str
    compute_type: str  # ignorado por providers cloud
    device: Literal["cuda", "cpu", "auto"]
    chunk_seconds: float
    vad_enabled: bool
    allow_cloud: bool
    description: str
    label: str


_PROFILES: dict[Profile, ProfileConfig] = {
    Profile.ECONOMY: ProfileConfig(
        profile=Profile.ECONOMY,
        provider="local",
        model="small",
        compute_type="int8_float16",
        device="auto",
        chunk_seconds=2.0,
        vad_enabled=True,
        allow_cloud=False,
        label="Leve",
        description="Modelo pequeno e rápido. Bom para computadores sem placa de vídeo.",
    ),
    Profile.BALANCED: ProfileConfig(
        profile=Profile.BALANCED,
        provider="local",
        model="turbo",
        compute_type="float16",
        device="auto",
        chunk_seconds=1.5,
        vad_enabled=True,
        allow_cloud=False,
        label="Equilibrado",
        description="Boa precisão com pouca espera. Recomendado com placa NVIDIA.",
    ),
    Profile.ULTRA_REALTIME: ProfileConfig(
        profile=Profile.ULTRA_REALTIME,
        provider="deepgram",
        model="nova-2",
        compute_type="float16",
        device="auto",
        chunk_seconds=0.25,
        vad_enabled=False,  # Deepgram faz VAD interno
        allow_cloud=True,
        label="Deepgram, na nuvem",
        description="O texto aparece quase na hora. O áudio é enviado ao Deepgram.",
    ),
    Profile.PREMIUM_ACCURACY: ProfileConfig(
        profile=Profile.PREMIUM_ACCURACY,
        provider="local",
        model="large-v3",
        compute_type="float16",
        device="auto",
        chunk_seconds=3.0,
        vad_enabled=True,
        allow_cloud=False,
        label="Máxima precisão",
        description="O modelo mais preciso. As falas demoram mais a aparecer.",
    ),
    Profile.OFFLINE_SAFE: ProfileConfig(
        profile=Profile.OFFLINE_SAFE,
        provider="local",
        model="turbo",
        compute_type="float16",
        device="auto",
        chunk_seconds=1.5,
        vad_enabled=True,
        allow_cloud=False,
        label="Só neste computador",
        description="Igual ao Equilibrado, com a nuvem bloqueada mesmo que haja chaves.",
    ),
}


def get_profile(profile: Profile | str) -> ProfileConfig:
    if isinstance(profile, str):
        profile = Profile(profile)
    return _PROFILES[profile]


def all_profiles() -> list[ProfileConfig]:
    return list(_PROFILES.values())
