import vapoursynth as vs
from vapoursynth import core
import vsmlrt
from vsmlrt import RIFE, RIFEModel, Backend
import os
from fractions import Fraction

# =============== Settings ===============

core.max_cache_size = 8192 #! 8Gb RAM

SC_THRESHOLD   = 0.10 # Recommended range: 0.08-0.16
# RIFE
RIFE_V         = 2 # _implementation
RIFE_FORMAT    = vs.RGBH # vs.RGBS not good for realtime on GPU < RTX3080 if TRT_FP16==False
RIFE_MULTI     = 2
RIFE_MODEL     = 425
# TensorRT
TRT_FP16       = True
TRT_STREAMS    = 2
TRT_CUDA_GRAPH = True
OUTPUT_FORMAT  = 1 # (0 - fp32,1 -fp16)

# ================ Source ================

if 'video_in' in globals():
    # MPV
    clip = video_in
else:
    src = globals().get('src', None)

    if src and os.path.isfile(src):
        clip = core.lsmas.LWLibavSource(src)
    else:
        raise ValueError(
            "Video not found!\n"
            "Example:\n"
            '  vspipe -c y4m rife.vpy - -a src="D:/video.mkv"\n'
            "  mpv --vf=vapoursynth=rife.vpy video.mkv"
        )

# ================= FPS ==================

if 'video_in' in globals():
    fps = Fraction(container_fps).limit_denominator(1000)
    fps_num = fps.numerator
    fps_den = fps.denominator
else:
    fps_num = clip.fps.numerator
    fps_den = clip.fps.denominator

# ================ Matrix ================

is_hd = clip.width > 1024 or clip.height >= 600
est_matrix = 1 if is_hd else 5

def ensure_matrix(clip):
    m = clip.get_frame(0).props.get('_Matrix')
    if m is None or m == 2:
        clip = core.std.SetFrameProps(clip, _Matrix=est_matrix)
    return clip

clip = ensure_matrix(clip)

# ========== Scene Change Detect =========

if clip.format.color_family in [vs.YUV, vs.GRAY]:
    sc_clip = core.std.ShufflePlanes(clip, planes=0, colorfamily=vs.GRAY)
else:
    sc_clip = core.resize.Bilinear(clip, format=vs.GRAY8, matrix=est_matrix)

sc_clip = sc_clip.misc.SCDetect(SC_THRESHOLD)

# ============== AddPadding ==============

# RIFE.TRT requires sizes that are multiples of 32(sometimes 64 or 128).
if RIFE_MODEL == 4251:
    mod = 128
else:
    mod = 32

pad_w = (-clip.width ) % mod
pad_h = (-clip.height) % mod

if pad_w or pad_h:
    clip = core.std.AddBorders(clip, right=pad_w, bottom=pad_h)

# ================ Resize ================

clip = core.resize.Bicubic(clip, format=RIFE_FORMAT)

clip = clip.std.CopyFrameProps(sc_clip, ["_SceneChangePrev", "_SceneChangeNext"])

# ============ Interpolation =============

clip = RIFE(
    clip,
    multi=RIFE_MULTI,
    model=RIFE_MODEL,
    _implementation=RIFE_V,
    backend=Backend.TRT(
        fp16=TRT_FP16,
        use_cuda_graph=TRT_CUDA_GRAPH,
        static_shape=True,
        num_streams=TRT_STREAMS,
        output_format=OUTPUT_FORMAT,
    ),
)

clip = core.std.AssumeFPS(clip, fpsnum=(fps_num * RIFE_MULTI), fpsden=fps_den)

# ============= Crop Padding =============

if pad_w or pad_h:
    clip = core.std.Crop(clip, right=pad_w, bottom=pad_h)

# ================ Output ================

clip = core.resize.Bicubic(clip, format=vs.YUV420P10, matrix=est_matrix)
clip.set_output()