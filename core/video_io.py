"""
core/video_io.py - Gestion stricte de la RAM et des fichiers vidéo temporaires (Chantier 5).
Écrit les vidéos uploadées en flux dans tempfile.NamedTemporaryFile, garantit la suppression
immédiate via os.remove() et appelle gc.collect() après chaque vidéo traitée.
"""

from contextlib import contextmanager
import gc
import os
import tempfile
from typing import Any, Dict, Iterator, List, Tuple


@contextmanager
def temporary_video_file(uploaded_file) -> Iterator[str]:
    """
    Context manager éphémère pour traiter une vidéo uploadée en flux sur disque
    sans accumuler d'images brutes en RAM :
    1. Crée un fichier temporaire unique (tempfile.NamedTemporaryFile)
    2. Écrit le flux binaire par blocs de 1 Mo
    3. Supprime explicitement le fichier (os.remove) et appelle gc.collect() en sortie
    """
    orig_name = getattr(uploaded_file, "name", "video.mp4") or "video.mp4"
    _, ext = os.path.splitext(orig_name)
    safe_ext = ext if ext.lower() in (".mp4", ".mov", ".avi", ".mkv", ".webm") else ".mp4"

    tmp_file = tempfile.NamedTemporaryFile(delete=False, prefix="caliperf_", suffix=safe_ext)
    tmp_path = tmp_file.name
    try:
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)

        if hasattr(uploaded_file, "read"):
            while True:
                chunk = uploaded_file.read(1024 * 1024)
                if not chunk:
                    break
                tmp_file.write(chunk)
        elif isinstance(uploaded_file, (bytes, bytearray)):
            tmp_file.write(uploaded_file)

        tmp_file.flush()
        tmp_file.close()

        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)

        yield tmp_path
    finally:
        try:
            if not tmp_file.closed:
                tmp_file.close()
        except Exception:
            pass
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        gc.collect()


def cleanup_temp_file_and_gc(file_path: str) -> None:
    """Supprime un fichier temporaire résiduel et déclenche une collecte mémoire."""
    try:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
    except Exception:
        pass
    gc.collect()


# ==============================================================================
# ROGNAGE TEMPOREL (TRIM) D'UN PLAN VIDÉO — Onglet 📹 Vidéo
# ==============================================================================

_MIN_TRIM_SPAN_SEC = 0.5


def _build_frame_timeline(video_path: str, duration_hint: float = 0.0) -> Tuple[List[float], float]:
    """
    Passe 1 : parcourt le flux (grab sans conversion) pour reconstruire la timeline
    réelle de chaque image en secondes. Robuste aux WebM MediaRecorder (FPS méta
    aberrant / nombre d'images inconnu) grâce aux PTS (CAP_PROP_POS_MSEC).
    Retourne (timeline_sec, fps_meta).
    """
    import cv2

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError("Impossible d'ouvrir la vidéo pour le rognage.")
    stamps_ms: List[float] = []
    try:
        fps_meta = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        while cap.grab():
            stamps_ms.append(float(cap.get(cv2.CAP_PROP_POS_MSEC) or 0.0))
    finally:
        cap.release()

    n = len(stamps_ms)
    if n == 0:
        return [], fps_meta

    pts_valid = n > 1 and stamps_ms[-1] > stamps_ms[0] and all(
        b >= a for a, b in zip(stamps_ms, stamps_ms[1:])
    )
    if pts_valid:
        t0 = stamps_ms[0]
        return [(ms - t0) / 1000.0 for ms in stamps_ms], fps_meta

    if 1.0 < fps_meta <= 240.0:
        step = 1.0 / fps_meta
    elif duration_hint and duration_hint > 0:
        step = float(duration_hint) / float(n)
    else:
        step = 1.0 / 30.0
    return [i * step for i in range(n)], fps_meta


def probe_video_duration(video_path: str, duration_hint: float = 0.0) -> float:
    """Durée réelle (s) d'une vidéo, calculée sur la timeline des images."""
    timeline, fps_meta = _build_frame_timeline(video_path, duration_hint)
    if not timeline:
        return 0.0
    if len(timeline) > 1:
        frame_dt = (timeline[-1] - timeline[0]) / float(len(timeline) - 1)
    else:
        frame_dt = 1.0 / fps_meta if fps_meta > 1.0 else 1.0 / 30.0
    return round(timeline[-1] + frame_dt, 3)


def _encode_frames_h264(frames_iter, out_path: str, fps: float, size: Tuple[int, int]) -> bool:
    """Encode en H.264 (lecture navigateur universelle) via PyAV si disponible."""
    try:
        import av  # type: ignore
    except Exception:
        return False
    from fractions import Fraction

    width, height = size
    rate = Fraction(int(round(fps * 100)), 100)
    import numpy as np

    container = av.open(out_path, mode="w", options={"movflags": "+faststart"})
    try:
        stream = container.add_stream("libx264", rate=rate)
        stream.width = width
        stream.height = height
        stream.pix_fmt = "yuv420p"
        stream.time_base = 1 / rate
        stream.options = {"preset": "veryfast", "crf": "22"}
        for idx, frame_bgr in enumerate(frames_iter):
            vf = av.VideoFrame.from_ndarray(
                np.ascontiguousarray(frame_bgr[:height, :width]), format="bgr24"
            )
            vf.pts = idx
            for packet in stream.encode(vf):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    finally:
        container.close()
    return True


def trim_video_file(
    video_path: str,
    start_sec: float,
    end_sec: float,
    duration_hint: float = 0.0,
) -> Dict[str, Any]:
    """
    Rogne temporellement un plan vidéo sur [start_sec, end_sec] (précision à l'image).

    - Timeline reconstruite sur les PTS réels (WebM MediaRecorder / MP4 / MOV).
    - FPS de sortie = cadence réelle mesurée sur la sélection (le TUT reste exact).
    - Encodage H.264 .mp4 via PyAV si disponible, sinon repli OpenCV mp4v .mp4.
    - Les images sont relues avec l'auto-orientation OpenCV (vidéos smartphone redressées).

    Retourne {"data", "mime_type", "ext", "fps", "frames", "duration_sec", "start_sec", "end_sec"}.
    """
    import cv2

    timeline, _fps_meta = _build_frame_timeline(video_path, duration_hint)
    if not timeline:
        raise ValueError("Aucune image lisible dans la vidéo.")

    start = max(0.0, float(start_sec or 0.0))
    end = float(end_sec) if end_sec is not None else timeline[-1] + 1.0
    if end - start < _MIN_TRIM_SPAN_SEC:
        raise ValueError(f"Sélection trop courte (minimum {_MIN_TRIM_SPAN_SEC:.1f} s).")

    keep_idx = [i for i, t in enumerate(timeline) if start - 1e-6 <= t < end]
    if len(keep_idx) < 2:
        raise ValueError("La sélection ne contient pas assez d'images.")

    first_i, last_i = keep_idx[0], keep_idx[-1]
    span = timeline[last_i] - timeline[first_i]
    out_fps = (len(keep_idx) - 1) / span if span > 0 else 30.0
    out_fps = float(min(120.0, max(5.0, out_fps)))
    kept_duration = len(keep_idx) / out_fps

    def _iter_kept_frames():
        cap = cv2.VideoCapture(video_path)
        try:
            idx = 0
            while idx <= last_i:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if idx >= first_i:
                    yield frame
                idx += 1
        finally:
            cap.release()

    # Dimensions (paires pour yuv420p) depuis la première image retenue
    first_frame = next(_iter_kept_frames(), None)
    if first_frame is None:
        raise ValueError("Lecture de la première image impossible.")
    h0, w0 = first_frame.shape[:2]
    size = (w0 - (w0 % 2), h0 - (h0 % 2))
    del first_frame

    out_tmp = tempfile.NamedTemporaryFile(delete=False, prefix="caliperf_trim_", suffix=".mp4")
    out_path = out_tmp.name
    out_tmp.close()
    try:
        encoded = False
        try:
            encoded = _encode_frames_h264(_iter_kept_frames(), out_path, out_fps, size)
        except Exception:
            encoded = False

        if not encoded:
            writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"), out_fps, size)
            if not writer.isOpened():
                raise ValueError("Aucun encodeur vidéo disponible pour le rognage.")
            try:
                for frame in _iter_kept_frames():
                    writer.write(frame[: size[1], : size[0]])
            finally:
                writer.release()

        with open(out_path, "rb") as fh:
            data = fh.read()
        if not data:
            raise ValueError("Le fichier rogné est vide.")
        return {
            "data": data,
            "mime_type": "video/mp4",
            "ext": ".mp4",
            "fps": round(out_fps, 2),
            "frames": len(keep_idx),
            "duration_sec": round(kept_duration, 2),
            "start_sec": round(timeline[first_i], 2),
            "end_sec": round(timeline[last_i] + 1.0 / out_fps, 2),
        }
    finally:
        cleanup_temp_file_and_gc(out_path)
