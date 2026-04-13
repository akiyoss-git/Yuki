"""Sprite composition from build-a-girl layers.

Layer order: body → eyes → shyness_marks → glasses → hair → hands (0-2)
"""
from typing import Optional

from PIL import Image, ImageTk

from config import ASSETS_DIR, SPRITE_HEIGHT, TRANSPARENT

_BUILD = ASSETS_DIR / "build-a-girl"

_cache:      dict[tuple, ImageTk.PhotoImage] = {}
_rgba_cache: dict[tuple, Image.Image]       = {}

_MAX_CACHE = 64


def _evict(cache: dict) -> None:
    """Удаляет половину кэша (FIFO) если превышен лимит."""
    if len(cache) > _MAX_CACHE:
        to_del = list(cache.keys())[: _MAX_CACHE // 2]
        for k in to_del:
            del cache[k]


def cache_clear() -> None:
    _cache.clear()
    _rgba_cache.clear()


def _overlay(base: Image.Image, path) -> Image.Image:
    """Paste layer on top of base using its alpha channel. No-op if file missing."""
    if not path.exists():
        return base
    layer = Image.open(path).convert("RGBA")
    base.paste(layer, mask=layer.split()[3])
    return base


def _load_shy_overlay(shy_level: str, size: tuple[int, int]) -> Optional[Image.Image]:
    """Load and resize shy marks (RGBA, NOT binarized — applied after bg composite)."""
    if shy_level == "shy":
        path = _BUILD / "shyness_marks" / "shy.png"
    elif shy_level == "very shy":
        path = _BUILD / "shyness_marks" / "very_shy.png"
    else:
        return None
    if not path.exists():
        return None
    return Image.open(path).convert("RGBA").resize(size, Image.LANCZOS)


def _compose_layers(
    emotion: str,
    shy_level: str,
    hands: tuple[str, ...],
    target_size: Optional[tuple[int, int]],
) -> Optional[Image.Image]:
    """Internal: compose RGBA image from layers (without shy marks). No binarization."""
    body_path = _BUILD / "body.png"
    if not body_path.exists():
        return None

    img = Image.open(body_path).convert("RGBA")

    eyes_path = _BUILD / "eyes" / f"{emotion}.png"
    if not eyes_path.exists():
        eyes_path = _BUILD / "eyes" / "neutral.png"
    img = _overlay(img, eyes_path)

    # shy marks excluded here — applied after binarization to preserve transparency

    img = _overlay(img, _BUILD / "glasses.png")
    img = _overlay(img, _BUILD / "hair.png")

    for hand in hands:
        img = _overlay(img, _BUILD / "hands" / f"{hand}.png")

    if target_size:
        img = img.resize(target_size, Image.LANCZOS)
    else:
        ratio = SPRITE_HEIGHT / img.height
        img = img.resize((int(img.width * ratio), SPRITE_HEIGHT), Image.LANCZOS)

    return img


def _rgba_to_photo(img: Image.Image, shy_level: str = "not shy") -> ImageTk.PhotoImage:
    """Binarize alpha, composite on bg, then overlay shy marks with original transparency."""
    r, g, b, a = img.split()
    a_bin = a.point(lambda x: 255 if x > 128 else 0)
    rgba = Image.merge("RGBA", (r, g, b, a_bin))
    bg = Image.new("RGB", img.size, TRANSPARENT)
    bg.paste(rgba, mask=a_bin)
    # shy marks applied after binarization — keeps their semi-transparency
    shy_overlay = _load_shy_overlay(shy_level, img.size)
    if shy_overlay:
        bg.paste(shy_overlay, mask=shy_overlay.split()[3])
    return ImageTk.PhotoImage(bg)


def compose_sprite(
    emotion: str,
    shy_level: str,
    hands: tuple[str, ...] = (),
    target_size: Optional[tuple[int, int]] = None,
) -> Optional[ImageTk.PhotoImage]:
    """Compose and cache a sprite from layers."""
    key = (emotion, shy_level, hands, target_size)
    if key in _cache:
        return _cache[key]
    img = _compose_layers(emotion, shy_level, hands, target_size)
    if img is None:
        return None
    photo = _rgba_to_photo(img, shy_level)
    _evict(_cache)
    _cache[key] = photo
    return photo


def compose_sprite_rgba(
    emotion: str,
    shy_level: str,
    hands: tuple[str, ...] = (),
    target_size: Optional[tuple[int, int]] = None,
) -> Optional[Image.Image]:
    """Return raw RGBA PIL Image (cached). Used for crossfade blending."""
    key = (emotion, shy_level, hands, target_size)
    if key in _rgba_cache:
        return _rgba_cache[key]
    img = _compose_layers(emotion, shy_level, hands, target_size)
    if img is None:
        return None
    _evict(_rgba_cache)
    _rgba_cache[key] = img
    return img


def blend_to_photo(
    img_a: Image.Image,
    img_b: Image.Image,
    alpha: float,
    shy_level: str = "not shy",
) -> ImageTk.PhotoImage:
    """Blend two RGBA sprites and return a PhotoImage (no binarization — for crossfade)."""
    blended = Image.blend(img_a, img_b, alpha)
    bg = Image.new("RGB", blended.size, TRANSPARENT)
    bg.paste(blended, mask=blended.split()[3])
    shy_overlay = _load_shy_overlay(shy_level, blended.size)
    if shy_overlay:
        bg.paste(shy_overlay, mask=shy_overlay.split()[3])
    return ImageTk.PhotoImage(bg)


def sprite_width() -> int:
    photo = compose_sprite("neutral", "not shy")
    return photo.width() if photo else 200
