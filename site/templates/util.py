"""Small formatting and escaping helpers shared by templates."""
import html
import json

ERROR_LABELS = {
    "position_error_m": "position",
    "rotation_error_deg": "rotation",
    "color_rgb_distance": "color",
    "energy_rel_pct": "energy",
    "shape_key_abs_error": "shape key",
}
ERROR_UNITS = {
    "position_error_m": "m",
    "rotation_error_deg": "deg",
    "color_rgb_distance": "",
    "energy_rel_pct": "%",
    "shape_key_abs_error": "",
}


def esc(value):
    return html.escape(str(value), quote=True)


def fmt_num(value, digits=2):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def fmt_pct(share):
    if share is None:
        return "-"
    return f"{share * 100:.0f}%"


def fmt_usd(value):
    if value is None:
        return "-"
    return f"${value:.3f}"


def fmt_int(value):
    if value is None:
        return "-"
    return f"{value:,}"


def data_json(obj):
    return esc(json.dumps(obj, separators=(",", ":")))


def param_error_summary(errors):
    if not errors:
        return "n/a"
    parts = []
    for key, value in errors.items():
        if key not in ERROR_LABELS:
            continue
        label = ERROR_LABELS[key]
        unit = ERROR_UNITS.get(key, "")
        text = f"{label} {fmt_num(value)}"
        if unit:
            text = f"{text} {unit}"
        parts.append(text)
    return ", ".join(parts) if parts else "n/a"


def model_mix_summary(mix):
    if not mix:
        return "n/a"
    return ", ".join(f"{name} x{count}" for name, count in mix.items())
