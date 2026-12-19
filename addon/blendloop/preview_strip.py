"""4-up candidate filmstrip + 1-click Diff Lens toggle via bpy.utils.previews."""

import os

from . import png_io
from .ui_helpers import format_candidate_label

MAX_CANDIDATES = 4


class PreviewStrip:
    """Holds icon previews for up to 4 candidates of the latest round."""

    def __init__(self):
        self._pcoll = None
        self._names = []
        self._candidates = []
        self._diff_lens = False
        self._errors = []

    def _collection(self):
        if self._pcoll is None:
            import bpy.utils.previews

            self._pcoll = bpy.utils.previews.new()
        return self._pcoll

    def clear(self):
        if self._pcoll is not None:
            import bpy.utils.previews

            bpy.utils.previews.remove(self._pcoll)
            self._pcoll = None
        self._names = []
        self._candidates = []
        self._errors = []

    def errors(self):
        return list(self._errors)

    def load_round(self, candidates, diff_lens=False, work_dir=None):
        """candidates: list of dicts with rgb_path, v_score, is_best, optional heatmap_rgb."""
        self.clear()
        self._diff_lens = bool(diff_lens)
        self._candidates = list(candidates)[:MAX_CANDIDATES]
        pcoll = self._collection()
        for index, candidate in enumerate(self._candidates):
            path = candidate.get("rgb_path")
            if diff_lens:
                heatmap = candidate.get("heatmap_rgb")
                if heatmap is not None and work_dir:
                    diff_path = os.path.join(work_dir, "filmstrip_%d_diff.png" % index)
                    try:
                        png_io.write_png_rgb(diff_path, heatmap)
                        path = diff_path
                    except (OSError, ValueError) as exc:
                        self._errors.append("candidate %d diff PNG: %s" % (index, exc))
            if not path or not os.path.exists(path):
                continue
            name = "candidate_%d" % index
            try:
                pcoll.load(name, path, "IMAGE")
                self._names.append(name)
            except (KeyError, RuntimeError, OSError) as exc:
                self._errors.append("candidate %d preview: %s" % (index, exc))

    def icon_id(self, index):
        name = "candidate_%d" % index
        if self._pcoll is None or name not in self._names:
            return 0
        try:
            return self._pcoll[name].icon_id
        except KeyError:
            return 0

    def image_size(self, index):
        """Loaded image size (headless Blender has no UI context, so icon_id is 0)."""
        name = "candidate_%d" % index
        if self._pcoll is None or name not in self._names:
            return (0, 0)
        try:
            size = self._pcoll[name].image_size
            return (int(size[0]), int(size[1]))
        except KeyError:
            return (0, 0)

    def label(self, index):
        candidate = self._candidates[index]
        return format_candidate_label(
            candidate.get("v_score", 0.0), candidate.get("is_best", False), self._diff_lens
        )

    def candidates(self):
        return list(self._candidates)
