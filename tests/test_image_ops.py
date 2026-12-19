"""Tests for blendloop.image_ops: center-crop + bilinear resize of references."""

import numpy as np
import pytest

from blendloop import image_ops


def test_prepare_reference_center_crops_and_resizes_to_square():
    # 100 tall x 200 wide: columns 0..199 carry increasing red; center crop keeps 50..149
    image = np.zeros((100, 200, 3), dtype=np.float64)
    image[:, :, 0] = np.linspace(0.0, 1.0, 200)[None, :]
    out = image_ops.prepare_reference(image, size=16)
    assert out.shape == (16, 16, 3)
    assert out.min() >= 0.0 and out.max() <= 1.0
    # left edge ~ column 50/199, right edge ~ column 149/199
    assert out[8, 0, 0] == pytest.approx(50 / 199, abs=0.02)
    assert out[8, -1, 0] == pytest.approx(149 / 199, abs=0.02)
    # green/blue channels stay zero
    assert np.allclose(out[:, :, 1:], 0.0)


def test_prepare_reference_identity_when_already_square_and_sized():
    rng = np.random.default_rng(5)
    image = rng.random((8, 8, 3))
    out = image_ops.prepare_reference(image, size=8)
    assert np.allclose(out, image)


def test_prepare_reference_handles_uint8_rgba_and_default_size():
    rgba = np.zeros((300, 500, 4), dtype=np.uint8)
    rgba[:, :, :3] = 200
    rgba[:, :, 3] = 255
    out = image_ops.prepare_reference(rgba)
    assert out.shape == (image_ops.REFERENCE_SIZE, image_ops.REFERENCE_SIZE, 3)
    assert out[0, 0] == pytest.approx(200 / 255, abs=1e-6)


def test_to_uint8_clips_and_rounds():
    arr = np.array([[[0.0, 0.5, 1.0], [-0.2, 1.3, 0.25]]])
    out = image_ops.to_uint8(arr)
    assert out.dtype == np.uint8
    assert out.tolist() == [[[0, 128, 255], [0, 255, 64]]]


def test_resize_rejects_empty_image():
    with pytest.raises(ValueError):
        image_ops.resize_bilinear(np.zeros((0, 4, 3)), 4)
