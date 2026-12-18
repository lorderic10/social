"""Model catalog shared by the CLI and the provider adapters."""

MINIMAX_H3_NC = "MiniMax-H3-NC"
VIDU_Q3_TURBO = "viduq3-turbo"
SPEECH_LIMITS = {"eleven_v3": 5000, "eleven_multilingual_v2": 10000, "eleven_flash_v2_5": 40000}
DIALOGUE_MODELS = ("eleven_v4", "eleven_v3")
ELEVEN_SFX = "eleven_text_to_sound_v3"
ELEVEN_MUSIC = "music_v2_5"
ELEVEN_SYNC = "eleven_lipsync_v1"


class AIError(ValueError):
    """A provider or protocol failure safe to display to the user."""


PROVIDERS = {
    "openai": {
        "name": "OpenAI", "default_model": "gpt-4.1-mini",
        "image_models": ["gpt-image-2.6-flare", "gpt-image-2.6-sunburst"], "video_models": [],
        "base_url": "https://api.openai.com/v1",
    },
    "anthropic": {
        "name": "Claude (Anthropic)", "default_model": "claude-sonnet-4-6",
        "image_models": [], "video_models": [],
        "base_url": "https://api.anthropic.com/v1",
    },
    "deepseek": {
        "name": "DeepSeek", "default_model": "deepseek-flash",
        "image_models": [], "video_models": [],
        "base_url": "https://api.deepseek.com",
    },
    "minimax": {
        "name": "MiniMax", "default_model": "MiniMax-M3.1-Flash",
        "image_models": ["image-01"], "video_models": ["MiniMax-Hailuo-2.3", MINIMAX_H3_NC],
        "base_url": "https://api.minimax.io/v1",
        "video_v2_url": "https://api.minimax.io/v2",
    },
    "vidu": {
        "name": "Vidu", "default_model": VIDU_Q3_TURBO, "chat": False,
        "image_models": [], "video_models": [VIDU_Q3_TURBO],
        "base_url": "https://api.vidu.com/ent/v2",
    },
    "elevenlabs": {
        "name": "ElevenLabs", "default_model": "eleven_v3", "chat": False,
        "image_models": [], "video_models": [],
        "audio_models": [*SPEECH_LIMITS, ELEVEN_SFX, ELEVEN_MUSIC],
        "dialogue_models": list(DIALOGUE_MODELS),
        "lipsync_models": [ELEVEN_SYNC],
        "base_url": "https://api.elevenlabs.io",
    },
}
