"""
headless_patches — Chromium headless 环境反检测补丁

修复 headless 模式下的指纹泄露:
  1. navigator.deviceMemory → 8GB
  2. navigator.hardwareConcurrency → 8 cores
  3. AudioContext.getFloatFrequencyData → 真实频谱值 (修复 -Infinity)
  4. speechSynthesis.getVoices → 6 个常见语音
  5. connection.rtt → 动态波动值 (修复固定 100)
  6. connection.downlink → 动态值

用法:
    from chromix.headless_patches import apply_patches
    apply_patches(context)  # context 是 BrowserContext
"""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext

PATCHES = {
    # 1. deviceMemory + hardwareConcurrency
    "memory": """
Object.defineProperty(navigator, 'deviceMemory', {
    get: () => 8, configurable: true, enumerable: true
});
Object.defineProperty(navigator, 'hardwareConcurrency', {
    get: () => 8, configurable: true, enumerable: true
});
""",

    # 2. AudioContext frequency data (fix -Infinity in headless)
    "audio": """
(() => {
    const orig = AnalyserNode.prototype.getFloatFrequencyData;
    AnalyserNode.prototype.getFloatFrequencyData = function(arr) {
        orig.call(this, arr);
        let bad = true;
        for (let i = 0; i < Math.min(arr.length, 10); i++) {
            if (arr[i] !== -Infinity && arr[i] !== 0) { bad = false; break; }
        }
        if (bad) {
            for (let i = 0; i < arr.length; i++) {
                const t = i / arr.length;
                arr[i] = -100 + 80 * Math.exp(-t * 3) + (Math.random() * 10 - 5);
            }
        }
    };
    const origByte = AnalyserNode.prototype.getByteFrequencyData;
    AnalyserNode.prototype.getByteFrequencyData = function(arr) {
        origByte.call(this, arr);
        let bad = true;
        for (let i = 0; i < Math.min(arr.length, 10); i++) {
            if (arr[i] !== 0) { bad = false; break; }
        }
        if (bad) {
            for (let i = 0; i < arr.length; i++) {
                const t = i / arr.length;
                arr[i] = Math.floor(255 * Math.exp(-t * 3) + Math.random() * 20);
            }
        }
    };
})();
""",

    # 3. speechSynthesis voices (fix 0 voices in headless)
    "voices": """
(() => {
    const fakeVoices = [
        {name:"Microsoft Xiaoxiao", lang:"zh-CN", localService:true, default:true},
        {name:"Microsoft Xiaoyi", lang:"zh-CN", localService:true, default:false},
        {name:"Google UK English Male", lang:"en-GB", localService:false, default:false},
        {name:"Google US English", lang:"en-US", localService:false, default:false},
        {name:"Microsoft Zira", lang:"en-US", localService:true, default:false},
        {name:"Microsoft David", lang:"en-US", localService:true, default:false},
    ];
    const voices = fakeVoices.map(v => {
        const voice = Object.create(SpeechSynthesisVoice.prototype);
        Object.defineProperties(voice, {
            name: {value: v.name, enumerable: true},
            lang: {value: v.lang, enumerable: true},
            localService: {value: v.localService, enumerable: true},
            default: {value: v.default, enumerable: true},
            voiceURI: {value: v.name, enumerable: true},
        });
        return voice;
    });
    function patch() {
        if (window.speechSynthesis && !window._chromix_voices_patched) {
            window._chromix_voices_patched = true;
            window.speechSynthesis.getVoices = () => voices;
            window.speechSynthesis.speak = (u) => {};
            setTimeout(() => {
                window.speechSynthesis.dispatchEvent(new Event('voiceschanged'));
            }, 50);
            return true;
        }
        return false;
    }
    if (!patch()) {
        const iv = setInterval(() => { if (patch()) clearInterval(iv); }, 50);
        setTimeout(() => clearInterval(iv), 5000);
    }
})();
""",

    # 4. connection.rtt + downlink (fix headless fixed values)
    "connection": """
(() => {
    if (!navigator.connection) return;
    Object.defineProperty(navigator.connection, 'rtt', {
        get: () => 20 + Math.floor(Math.random() * 15),
        configurable: true,
    });
    Object.defineProperty(navigator.connection, 'downlink', {
        get: () => +(2 + Math.random() * 8).toFixed(1),
        configurable: true,
    });
    Object.defineProperty(navigator.connection, 'effectiveType', {
        get: () => '4g',
        configurable: true,
    });
})();
""",
}


def apply_patches(context: "BrowserContext", *, patches: list[str] | None = None) -> "BrowserContext":
    """Apply headless anti-detection patches to a BrowserContext.

    Args:
        context: Playwright BrowserContext
        patches: Which patches to apply. None = all. Options: "memory", "audio", "voices", "connection"

    Returns:
        The same context (for chaining).
    """
    selected = patches or list(PATCHES.keys())
    for name in selected:
        if name in PATCHES:
            context.add_init_script(PATCHES[name])
    return context


def get_voices_js(voices: list[dict] | None = None) -> str:
    """Generate voices injection JS for custom voice list.

    Args:
        voices: List of dicts with keys: name, lang, localService, default

    Returns:
        JavaScript string to inject via add_init_script or page.evaluate
    """
    import json
    default_voices = voices or [
        {"name": "Microsoft Xiaoxiao", "lang": "zh-CN", "localService": True, "default": True},
        {"name": "Microsoft Xiaoyi", "lang": "zh-CN", "localService": True, "default": False},
        {"name": "Google UK English Male", "lang": "en-GB", "localService": False, "default": False},
        {"name": "Google US English", "lang": "en-US", "localService": False, "default": False},
        {"name": "Microsoft Zira", "lang": "en-US", "localService": True, "default": False},
        {"name": "Microsoft David", "lang": "en-US", "localService": True, "default": False},
    ]
    return f"""
(() => {{
    const fakeVoices = {json.dumps(default_voices)};
    const voices = fakeVoices.map(v => {{
        const voice = Object.create(SpeechSynthesisVoice.prototype);
        Object.defineProperties(voice, {{
            name: {{value: v.name, enumerable: true}},
            lang: {{value: v.lang, enumerable: true}},
            localService: {{value: v.localService, enumerable: true}},
            default: {{value: v.default, enumerable: true}},
            voiceURI: {{value: v.name, enumerable: true}},
        }});
        return voice;
    }});
    function patch() {{
        if (window.speechSynthesis && !window._chromix_voices_patched) {{
            window._chromix_voices_patched = true;
            window.speechSynthesis.getVoices = () => voices;
            window.speechSynthesis.speak = (u) => {{}};
            setTimeout(() => {{
                window.speechSynthesis.dispatchEvent(new Event('voiceschanged'));
            }}, 50);
            return true;
        }}
        return false;
    }}
    if (!patch()) {{
        const iv = setInterval(() => {{ if (patch()) clearInterval(iv); }}, 50);
        setTimeout(() => clearInterval(iv), 5000);
    }}
}})();
"""
