from collections.abc import Iterable, Iterator
from contextlib import suppress
from importlib.metadata import PackageNotFoundError, version
from numbers import Number
from os.path import abspath, dirname, join
from typing import Literal, overload
from uuid import uuid4

from glue.core import BaseData
from glue.core.subset_group import GroupedSubset
from glue.viewers.common.state import ViewerState
from glue.viewers.common.viewer import LayerArtist, Viewer
from glue.viewers.common3d.layer_state import LayerState3D
from glue.viewers.common3d.viewer_state import ViewerState3D
from glue.viewers.volume3d.layer_state import VolumeLayerState3D
from glue.viewers.volume3d.viewer_state import VolumeViewerState3D
from numpy import array, inf, isnan, ndarray

try:
    IPYVUETIFY_MAJOR_VERSION = int(version("ipyvuetify").split(".")[0])
except PackageNotFoundError:
    IPYVUETIFY_MAJOR_VERSION = None


# Backwards compatibility for Python < 3.10
try:
    from types import NoneType
except ImportError:
    NoneType = type(None)


__all__ = [
    "AR_ICON",
    "PACKAGE_DIR",
    "RESOURCES_DIR",
    "NoneType",
    "alpha_composite",
    "binned_opacity",
    "bounds_3d_from_layers",
    "bring_into_clip",
    "clamp",
    "clamped_opacity",
    "data_count",
    "data_for_layer",
    "export_label_for_layer",
    "frb_for_layer",
    "get_resolution",
    "hex_to_components",
    "is_volume_viewer",
    "isomax_for_layer",
    "isomin_for_layer",
    "iterable_has_nan",
    "iterator_count",
    "layer_color",
    "layers_to_export",
    "mask_for_bounds",
    "ndarray_has_nan",
    "offset_triangles",
    "slope_intercept_between",
    "unique_id",
    "xyz_bounds",
    "xyz_for_layer",
]


PACKAGE_DIR = dirname(abspath(__file__))
AR_ICON = abspath(join(dirname(__file__), "ar.png"))
RESOURCES_DIR = join(PACKAGE_DIR, "resources")

Bounds = list[tuple[float, float]]
BoundsWithResolution = list[tuple[float, float, int]]


def data_count(layers: Iterable[LayerArtist | LayerState3D]) -> int:
    """
    Count the number of unique Data objects (either directly or as parents of subsets)
    used in the set of layers
    """
    data = {layer.layer if isinstance(layer.layer, BaseData) else layer.layer.data for layer in layers}
    return len(data)


def export_label_for_layer(layer: LayerArtist | LayerState3D,
                           add_data_label: bool = True) -> str:
    if (not add_data_label) or isinstance(layer.layer, BaseData):
        return layer.layer.label
    else:
        data = layer.layer.data
        return f"{layer.layer.label} ({data.label})"


def layers_to_export(viewer: Viewer) -> list[LayerArtist]:
    return list(filter(lambda artist: artist.enabled and artist.visible, viewer.layers))


def isomin_for_layer(viewer_state: ViewerState, layer_state: VolumeLayerState3D) -> float:
    if isinstance(layer_state.layer, GroupedSubset):
        for viewer_layer in viewer_state.layers:
            if viewer_layer.layer is layer_state.layer.data:
                return viewer_layer.vmin

    return layer_state.vmin


def isomax_for_layer(viewer_state: ViewerState, layer_state: VolumeLayerState3D) -> float:
    if isinstance(layer_state.layer, GroupedSubset):
        for viewer_layer in viewer_state.layers:
            if viewer_layer.layer is layer_state.layer.data:
                return viewer_layer.vmax

    return layer_state.vmax


@overload
def xyz_bounds(viewer_state: ViewerState3D, with_resolution: Literal[False]) -> Bounds: ...


@overload
def xyz_bounds(viewer_state: ViewerState3D, with_resolution: Literal[True]) -> BoundsWithResolution: ...


def xyz_bounds(viewer_state: ViewerState3D, with_resolution: bool) -> Bounds | BoundsWithResolution:
    bounds: Bounds = [(viewer_state.x_min, viewer_state.x_max),
                      (viewer_state.y_min, viewer_state.y_max),
                      (viewer_state.z_min, viewer_state.z_max)]
    if with_resolution:
        resolution = get_resolution(viewer_state)
        return [(*b, resolution) for b in bounds]

    return bounds


@overload
def bounds_3d_from_layers(viewer_state: ViewerState3D,
                          layer_states: Iterable[LayerState3D],
                          with_resolution: Literal[False]) -> Bounds: ...


@overload
def bounds_3d_from_layers(viewer_state: ViewerState3D,
                          layer_states: Iterable[LayerState3D],
                          with_resolution: Literal[True]) -> BoundsWithResolution: ...


def bounds_3d_from_layers(viewer_state: ViewerState3D,
                          layer_states: Iterable[LayerState3D],
                          with_resolution: bool) -> Bounds | BoundsWithResolution:
    mins = [inf, inf, inf]
    maxes = [-inf, -inf, -inf]
    atts = viewer_state.x_att, viewer_state.y_att, viewer_state.z_att
    for state in layer_states:
        data = state.layer.layer
        mins = [min(min(data[att]), m) for m, att in zip(mins, atts)]
        maxes = [max(max(data[att]), m) for m, att in zip(maxes, atts)]
    bounds = [(lo, hi) for lo, hi in zip(mins, maxes)]
    if with_resolution:
        resolution = get_resolution(viewer_state)
        return [(*b, resolution) for b in bounds]

    return bounds


def slope_intercept_between(a: list[float] | tuple[float, float],
                            b: list[float] | tuple[float, float]) -> tuple[float, float]:
    slope = (b[1] - a[1]) / (b[0] - a[0])
    intercept = b[1] - slope * b[0]
    return slope, intercept


def clip_linear_transformations(bounds: Bounds | BoundsWithResolution,
                                clip_size: float = 1.0,
                                stretches: tuple[float, float, float] = (1.0, 1.0, 1.0)):
    ranges = [abs(bds[1] - bds[0]) for bds in bounds]
    max_side = max(rg * stretch for rg, stretch in zip(ranges, stretches))
    line_data = []
    for bds, rg, stretch in zip(bounds, ranges, stretches):
        frac = rg * stretch / max_side
        target = frac * clip_size
        line_data.append(slope_intercept_between((bds[0], -target), (bds[1], target)))
    return line_data


# TODO: Make this better?
# glue-plotly has had to deal with similar issues,
# the utilities there are at least better than this
def layer_color(layer_state: LayerState3D) -> str:
    layer_color = layer_state.color
    if layer_color == '0.35' or layer_color == '0.75':
        layer_color = '#808080'
    return layer_color


def clip_sides(viewer_state: ViewerState3D,
               clip_size: float = 1.0) -> tuple[float, float, float]:

    stretches = get_stretches(viewer_state)
    bounds = xyz_bounds(viewer_state, with_resolution=False)
    resolution = get_resolution(viewer_state)
    x_range = viewer_state.x_max - viewer_state.x_min
    y_range = viewer_state.y_max - viewer_state.y_min
    z_range = viewer_state.z_max - viewer_state.z_min
    x_spacing = x_range / resolution
    y_spacing = y_range / resolution
    z_spacing = z_range / resolution
    sides = (x_spacing, y_spacing, z_spacing)
    if viewer_state.native_aspect:
        clip_transforms = clip_linear_transformations(bounds,
                                                      clip_size=clip_size,
                                                      stretches=stretches)
        return tuple(s * transform[0] for s, transform in zip(sides, clip_transforms))
    else:
        max_stretch = max(stretches)
        return tuple(2 * clip_size * stretch / (max_stretch * resolution) for stretch in stretches)


def bring_into_clip(data,
                    bounds: Bounds | BoundsWithResolution,
                    clip_size: float = 1.0,
                    preserve_aspect: bool = True,
                    stretches: tuple[float, float, float] = (1.0, 1.0, 1.0)):
    if preserve_aspect:
        line_data = clip_linear_transformations(bounds=bounds, clip_size=clip_size, stretches=stretches)
    else:
        line_data = [slope_intercept_between([bds[0], -stretch], [bds[1], stretch])
                     for bds, stretch in zip(bounds, stretches)]

    scaled = [[m * d + b for d in data[idx]] for idx, (m, b) in enumerate(line_data)]

    return scaled


def mask_for_bounds(viewer_state: ViewerState3D,
                    layer_state: LayerState3D,
                    bounds: Bounds | BoundsWithResolution):
    data = layer_state.layer
    bounds = [(min(b), max(b)) for b in bounds]
    return (data[viewer_state.x_att] >= bounds[0][0]) & \
           (data[viewer_state.x_att] <= bounds[0][1]) & \
           (data[viewer_state.y_att] >= bounds[1][0]) & \
           (data[viewer_state.y_att] <= bounds[1][1]) & \
           (data[viewer_state.z_att] >= bounds[2][0]) & \
           (data[viewer_state.z_att] <= bounds[2][1])


def get_stretches(viewer_state: ViewerState3D) -> tuple[float, float, float]:
    return tuple(
            getattr(viewer_state, f"{axis}_stretch", 1.0)
            for axis in ("x", "y", "z")
    )


# TODO: Worry about efficiency later
# and just generally make this better
def xyz_for_layer(viewer_state: ViewerState3D,
                  layer_state: LayerState3D,
                  scaled: bool = False,
                  preserve_aspect: bool = True,
                  mask: ndarray | None = None) -> ndarray:
    xs = layer_state.layer[viewer_state.x_att][mask]
    ys = layer_state.layer[viewer_state.y_att][mask]
    zs = layer_state.layer[viewer_state.z_att][mask]
    vals = [xs, ys, zs]

    if scaled:
        stretches = get_stretches(viewer_state)
        bounds = xyz_bounds(viewer_state, with_resolution=False)
        vals = bring_into_clip(vals, bounds, preserve_aspect=preserve_aspect, stretches=stretches)

    return array(list(zip(*vals)))


def hex_to_components(color: str) -> list[int]:
    return [int(color[idx:idx+2], 16) for idx in range(1, len(color), 2)]


def color_component_to_hex(c: float) -> str:
    return hex(round(c * 255))[2:].zfill(2)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    return "#" + "".join(color_component_to_hex(c) for c in (r, g, b))


def unique_id() -> str:
    return uuid4().hex


def alpha_composite(over: list[float], under: list[float]) -> list[float]:
    alpha_o = over[3] if len(over) == 4 else 1
    alpha_u = under[3] if len(under) == 4 else 1
    rgb_o = over[:3]
    rgb_u = under[:3]
    alpha_new = alpha_o + alpha_u * (1 - alpha_o)
    rgba_new = [
        (co * alpha_o + cu * alpha_u * (1 - alpha_o)) / alpha_new
        for co, cu in zip(rgb_o, rgb_u)
    ]
    rgba_new.append(alpha_new)
    return rgba_new


def data_for_layer(layer_or_state: LayerArtist | LayerState3D) -> BaseData:
    if isinstance(layer_or_state.layer, BaseData):
        return layer_or_state.layer
    else:
        return layer_or_state.layer.data


def frb_for_layer(viewer_state: ViewerState,
                  layer_or_state: LayerArtist | LayerState3D,
                  bounds: BoundsWithResolution) -> ndarray:

    bounds = list(reversed(bounds))
    data = data_for_layer(layer_or_state)
    layer_state = layer_or_state if isinstance(layer_or_state, LayerState3D) else layer_or_state.state
    is_data_layer = data is layer_or_state.layer
    target_data = getattr(viewer_state, 'reference_data', data)
    data_frb = data.compute_fixed_resolution_buffer(
        target_data=target_data,
        bounds=bounds,
        target_cid=layer_state.attribute
    )

    if is_data_layer:
        return data_frb
    else:
        subcube = data.compute_fixed_resolution_buffer(
            target_data=target_data,
            bounds=bounds,
            subset_state=layer_state.layer.subset_state
        )
        return subcube * data_frb


def ndarray_has_nan(arr: ndarray) -> bool:
    return bool(isnan(arr).any())


def iterable_has_nan(arr: Iterable[float]) -> bool:
    return any(isnan(x) for x in arr)


def iterator_count(iter: Iterator) -> int:
    """
    Returns the size of an iterator.
    Note that this consumes the iterator.
    """
    return sum(1 for _ in iter)


def is_volume_viewer(viewer: Viewer) -> bool:
    if isinstance(viewer.state, VolumeViewerState3D):
        return True
    try:
        from glue_jupyter.ipyvolume.volume import IpyvolumeVolumeView
        if isinstance(viewer, IpyvolumeVolumeView):
            return True
    except ImportError:
        pass

    return False


def get_resolution(viewer_state):
    resolution = getattr(viewer_state, "resolution", None)
    if resolution is not None:
        return resolution

    resolutions = tuple(getattr(state, "max_resolution", None)
                                for state in viewer_state.layers)

    with suppress(ValueError):
        return max((res for res in resolutions if res is not None), default=256)

    return 256


# TODO: What is the right typing here?
def clamp(value: Number, minimum: Number, maximum: Number) -> Number:
    return min(max(value, minimum), maximum)


def clamped_opacity(opacity: float) -> float:
    return clamp(opacity, 0, 1)


def clamp_with_resolution(value: Number, minimum: Number, maximum: Number, resolution: Number) -> Number:
    return clamp(round(value / resolution) * resolution, minimum, maximum)


def binned_opacity(raw_opacity: float, resolution: float) -> float:
    return clamp_with_resolution(raw_opacity, 0, 1, resolution)


def offset_triangles(triangle_indices, offset):
    return [tuple(idx + offset for idx in triangle) for triangle in triangle_indices]


def instance_attribute(instance, attribute, fallback):
    return attribute if hasattr(instance, attribute) else fallback


def is_bit_set(value: int, bit: int):
    return value & (2**bit) > 0


def set_bit_on(value: int, bit: int):
    return value | (2**bit)
        
