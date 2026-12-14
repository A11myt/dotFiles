"""Mini-Renderer für die Matugen-Templates (nur die Syntax, die dieses Repo nutzt) mit einer festen Palette.

Unterstützt: {{colors.<name>.<default|dark|light>.<feld>}}, {{base16.<name>.default.<feld>}}, {{image}}, {{mode}}
und Schleifen `<* for name, value in colors *> … {{name}} … {{value.default.hex}} … <* endfor *>`.
Alles andere (Filter, if, unbekannte Farbnamen) ist ein Fehler – lieber hier auffallen als still eine
kaputte Datei schreiben. Feldnamen wie in Matugen: hex, hex_stripped, rgb, rgba, red, green, blue, alpha.
"""
import hashlib
import re

# Farbnamen, die Matugen (Material 3) erzeugt
COLOR_NAMES = """background error error_container inverse_on_surface inverse_primary inverse_surface on_background
on_error on_error_container on_primary on_primary_container on_primary_fixed on_primary_fixed_variant on_secondary
on_secondary_container on_secondary_fixed on_secondary_fixed_variant on_surface on_surface_variant on_tertiary
on_tertiary_container on_tertiary_fixed on_tertiary_fixed_variant outline outline_variant primary primary_container
primary_fixed primary_fixed_dim scrim secondary secondary_container secondary_fixed secondary_fixed_dim shadow
source_color surface surface_bright surface_container surface_container_high surface_container_highest
surface_container_low surface_container_lowest surface_dim surface_tint surface_variant tertiary tertiary_container
tertiary_fixed tertiary_fixed_dim""".split()
BASE16_NAMES = [f"base0{c}" for c in "0123456789abcdef"]


def _hex(name: str) -> str:
    """Feste, aber pro Name unterschiedliche Farbe (damit Verwechslungen im Test auffallen)."""
    return "#" + hashlib.sha1(name.encode()).hexdigest()[:6]


PALETTE = {n: _hex(n) for n in COLOR_NAMES}
BASE16 = {n: _hex("b16" + n) for n in BASE16_NAMES}


class TemplateError(ValueError):
    pass


def field(hex_color: str, name: str) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    values = {
        "hex": hex_color, "hex_stripped": hex_color[1:], "red": str(r), "green": str(g), "blue": str(b),
        "alpha": "1", "rgb": f"rgb({r}, {g}, {b})", "rgba": f"rgba({r}, {g}, {b}, 1)",
    }
    if name not in values:
        raise TemplateError(f"unbekanntes Farbfeld '{name}'")
    return values[name]


def lookup(expr: str, ctx: dict) -> str:
    if "|" in expr:
        raise TemplateError(f"Filter nicht unterstützt: {{{{{expr}}}}}")
    parts = expr.split(".")
    if parts[0] in ("image", "mode", "name") and len(parts) == 1:
        if parts[0] not in ctx:
            raise TemplateError(f"'{parts[0]}' ist hier nicht definiert")
        return ctx[parts[0]]
    if parts[0] == "value" and "value" in ctx and len(parts) == 3:
        return field(ctx["value"], parts[2])
    if parts[0] in ("colors", "base16") and len(parts) == 4:
        table = ctx.get("palette", PALETTE) if parts[0] == "colors" else BASE16
        if parts[1] not in table:
            raise TemplateError(f"unbekannte Farbe {parts[0]}.{parts[1]}")
        if parts[2] not in ("default", "dark", "light"):
            raise TemplateError(f"unbekannter Modus '{parts[2]}' in {{{{{expr}}}}}")
        return field(table[parts[1]], parts[3])
    raise TemplateError(f"unbekannter Ausdruck {{{{{expr}}}}}")


def _subst(text: str, ctx: dict) -> str:
    return re.sub(r"\{\{\s*(.*?)\s*\}\}", lambda m: lookup(m.group(1), ctx), text)


LOOP = re.compile(r"<\*\s*for\s+name\s*,\s*value\s+in\s+colors\s*\*>\n?(.*?)<\*\s*endfor\s*\*>\n?", re.S)


def render(text: str, image: str = "/tmp/wall.jpg", mode: str = "dark", palette: dict | None = None) -> str:
    """palette: echte Farben (tests/paletten.py) statt der Testpalette – gleiche Namen."""
    pal = palette or PALETTE
    ctx = {"image": image, "mode": mode, "palette": pal}

    def loop(m):
        return "".join(_subst(m.group(1), {**ctx, "name": n, "value": pal[n]}) for n in sorted(pal))

    out = LOOP.sub(loop, text)
    rest = re.search(r"<\*.*?\*>", out)
    if rest:
        raise TemplateError(f"Block nicht unterstützt: {rest.group(0)}")
    return _subst(out, ctx)
