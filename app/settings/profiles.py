"""Perfis operacionais do TranscreveAi.

Cada perfil resolve para um conjunto de parametros (provider, modelo, compute_type, janela)
para evitar que a UI precise expor todos os botoes possiveis de uma vez.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal


class Profile(str, Enum):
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
    overlap_seconds: float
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
        overlap_seconds=0.3,
        vad_enabled=True,
        allow_cloud=False,
        label="Economy (CPU/GPU leve)",
        description="Modelo pequeno, baixo consumo. Bom para hardware modesto.",
    ),
    Profile.BALANCED: ProfileConfig(
        profile=Profile.BALANCED,
        provider="local",
        model="distil-large-v3",
        compute_type="float16",
        device="cuda",
        chunk_seconds=1.5,
        overlap_seconds=0.3,
        vad_enabled=True,
        allow_cloud=False,
        label="Balanced (RTX, distil-large-v3) - padrao",
        description="Padrao recomendado para RTX 4050. Baixa latencia, alta qualidade local.",
    ),
    Profile.ULTRA_REALTIME: ProfileConfig(
        profile=Profile.ULTRA_REALTIME,
        provider="deepgram",
        model="nova-2",
        compute_type="float16",
        device="auto",
        chunk_seconds=0.25,
        overlap_seconds=0.0,
        vad_enabled=False,  # Deepgram faz VAD interno
        allow_cloud=True,
        label="Ultra Realtime (Deepgram cloud)",
        description="Streaming cloud Deepgram. Requer DEEPGRAM_API_KEY e opt-in explicito.",
    ),
    Profile.PREMIUM_ACCURACY: ProfileConfig(
        profile=Profile.PREMIUM_ACCURACY,
        provider="local",
        model="large-v3",
        compute_type="float16",
        device="cuda",
        chunk_seconds=3.0,
        overlap_seconds=0.5,
        vad_enabled=True,
        allow_cloud=False,
        label="Premium Accuracy (large-v3 local)",
        description="Maxima qualidade local com large-v3. Latencia maior; usar para refinamento.",
    ),
    Profile.OFFLINE_SAFE: ProfileConfig(
        profile=Profile.OFFLINE_SAFE,
        provider="local",
        model="distil-large-v3",
        compute_type="float16",
        device="auto",
        chunk_seconds=1.5,
        overlap_seconds=0.3,
        vad_enabled=True,
        allow_cloud=False,
        label="Offline Safe (cloud bloqueado)",
        description="Mesmo com API keys configuradas, qualquer provider cloud e bloqueado.",
    ),
}


def get_profile(profile: Profile | str) -> ProfileConfig:
    if isinstance(profile, str):
        profile = Profile(profile)
    return _PROFILES[profile]


def all_profiles() -> list[ProfileConfig]:
    return list(_PROFILES.values())
