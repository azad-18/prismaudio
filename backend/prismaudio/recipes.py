"""Built-in editable *.prismaudio.json workflow recipes showcasing PrismAudio's unique capabilities."""

from __future__ import annotations

from .models import GraphEdge, GraphNode, GraphSpec


def get_builtin_recipes() -> list[GraphSpec]:
    return [
        GraphSpec(
            id="vocal-peel-xray",
            name="Vocal & Instrument Peel + Bleed X-Ray",
            description="Signature workflow: generates a degraded 4-stem studio mix, repairs peaks/hum/noise, peels into Vocals/Drums/Bass/Other, checks Bleed X-Ray energy conservation, and monitors Health + BPM/Key.",
            nodes=[
                GraphNode(
                    id="src",
                    type="synthetic_demo",
                    label="Studio Demo Mix",
                    position={"x": 40, "y": 170},
                    params={"preset": "degraded_studio", "duration_sec": 6.0, "sample_rate": 44100},
                ),
                GraphNode(
                    id="health_in",
                    type="health_analyze",
                    label="Input Health Check",
                    position={"x": 300, "y": 30},
                    params={},
                ),
                GraphNode(
                    id="peel",
                    type="cascade_peel",
                    label="Cascade Peel 4-Stem",
                    position={"x": 300, "y": 210},
                    params={
                        "drum_sharpness": 2.2,
                        "vocal_focus": 2.0,
                        "bass_cutoff_hz": 235.0,
                        "mode": "exact",
                        "residual_reinjection": 1.0,
                    },
                ),
                GraphNode(
                    id="xray",
                    type="bleed_xray",
                    label="Bleed X-Ray Verifier",
                    position={"x": 600, "y": 140},
                    params={},
                ),
                GraphNode(
                    id="vox_clean",
                    type="wiener_denoise",
                    label="Vocal Denoiser",
                    position={"x": 600, "y": 310},
                    params={"strength": 0.68, "smoothing": 0.65, "floor_db": -26.0},
                ),
                GraphNode(
                    id="music_info",
                    type="beat_key_analyze",
                    label="BPM & Key Detector",
                    position={"x": 300, "y": 405},
                    params={},
                ),
                GraphNode(
                    id="master",
                    type="loudness_norm",
                    label="Vocal Master (-14 LUFS)",
                    position={"x": 880, "y": 310},
                    params={"target_lufs": -14.0, "ceiling_db": -1.0},
                ),
                GraphNode(
                    id="health_out",
                    type="health_analyze",
                    label="Output Health Check",
                    position={"x": 1140, "y": 310},
                    params={},
                ),
            ],
            edges=[
                GraphEdge(id="e1", source="src", source_port="audio", target="health_in", target_port="audio"),
                GraphEdge(id="e2", source="src", source_port="audio", target="peel", target_port="audio"),
                GraphEdge(id="e3", source="src", source_port="audio", target="xray", target_port="mix"),
                GraphEdge(id="e4", source="peel", source_port="stems", target="xray", target_port="stems"),
                GraphEdge(id="e5", source="peel", source_port="vocals", target="vox_clean", target_port="audio"),
                GraphEdge(id="e6", source="src", source_port="audio", target="music_info", target_port="audio"),
                GraphEdge(id="e7", source="vox_clean", source_port="audio", target="master", target_port="audio"),
                GraphEdge(id="e8", source="master", source_port="audio", target="health_out", target_port="audio"),
            ],
        ),
        GraphSpec(
            id="podcast-rescue",
            name="Podcast Voice Rescue & Auto-Master",
            description="Full restoration chain for noisy voice recordings: De-Clip -> 60 Hz Hum Notch -> De-Click -> Wiener Denoise -> De-Esser -> Glue Compressor -> -16 LUFS.",
            nodes=[
                GraphNode(
                    id="src",
                    type="synthetic_demo",
                    label="Noisy Podcast Source",
                    position={"x": 30, "y": 160},
                    params={"preset": "noisy_podcast", "duration_sec": 6.0, "sample_rate": 44100},
                ),
                GraphNode(id="h_before", type="health_analyze", label="Before Health", position={"x": 280, "y": 30}),
                GraphNode(id="hum", type="hum_notch", label="60 Hz Hum Notch", position={"x": 280, "y": 210}, params={"base_freq": 60.0, "harmonics": 5, "q": 30.0}),
                GraphNode(id="click", type="declicker", label="Impulse De-Clicker", position={"x": 520, "y": 210}, params={"sensitivity": 0.68}),
                GraphNode(id="denoise", type="wiener_denoise", label="Wiener Denoiser", position={"x": 760, "y": 210}, params={"strength": 0.78, "smoothing": 0.65}),
                GraphNode(id="comp", type="compressor", label="Voice Compressor", position={"x": 1000, "y": 210}, params={"threshold_db": -20.0, "ratio": 3.5, "makeup_db": 3.0}),
                GraphNode(id="norm", type="loudness_norm", label="Broadcast -16 LUFS", position={"x": 1240, "y": 210}, params={"target_lufs": -16.0, "ceiling_db": -1.0}),
                GraphNode(id="h_after", type="health_analyze", label="After Health", position={"x": 1480, "y": 210}),
            ],
            edges=[
                GraphEdge(id="p1", source="src", source_port="audio", target="h_before", target_port="audio"),
                GraphEdge(id="p2", source="src", source_port="audio", target="hum", target_port="audio"),
                GraphEdge(id="p3", source="hum", source_port="audio", target="click", target_port="audio"),
                GraphEdge(id="p4", source="click", source_port="audio", target="denoise", target_port="audio"),
                GraphEdge(id="p5", source="denoise", source_port="audio", target="comp", target_port="audio"),
                GraphEdge(id="p6", source="comp", source_port="audio", target="norm", target_port="audio"),
                GraphEdge(id="p7", source="norm", source_port="audio", target="h_after", target_port="audio"),
            ],
        ),
        GraphSpec(
            id="surgical-repair",
            name="Surgical Spectrogram Repair & Null Test",
            description="Draw time-frequency patches directly over coughs, hum, or bleed and listen to the exact removed signal via the Phase-Invert Null Diff mixer.",
            nodes=[
                GraphNode(
                    id="src",
                    type="synthetic_demo",
                    label="Studio Mix",
                    position={"x": 40, "y": 160},
                    params={"preset": "clean_studio", "duration_sec": 6.0, "sample_rate": 44100},
                ),
                GraphNode(
                    id="patch",
                    type="spectral_patch",
                    label="Surgical Patch Mask",
                    position={"x": 320, "y": 160},
                    params={
                        "patches": [
                            {
                                "id": "demo-patch-1",
                                "t0": 1.2,
                                "t1": 2.4,
                                "f0": 450.0,
                                "f1": 1800.0,
                                "gain_db": -28.0,
                                "mode": "attenuate",
                                "feather": 0.25,
                            }
                        ]
                    },
                ),
                GraphNode(
                    id="null_diff",
                    type="stem_mixer",
                    label="Null Diff (Removed Audio)",
                    position={"x": 620, "y": 160},
                    params={"gain_a_db": 0.0, "gain_b_db": 0.0, "invert_b": True},
                ),
            ],
            edges=[
                GraphEdge(id="s1", source="src", source_port="audio", target="patch", target_port="audio"),
                GraphEdge(id="s2", source="src", source_port="audio", target="null_diff", target_port="a"),
                GraphEdge(id="s3", source="patch", source_port="audio", target="null_diff", target_port="b"),
            ],
        ),
        GraphSpec(
            id="hpss-midside-matrix",
            name="Harmonic / Drum + Mid/Side Split",
            description="Dual-stage physics split: separates drums from tonal music via HPSS, then separates center vocals from wide stereo pads via Mid/Side focus.",
            nodes=[
                GraphNode(
                    id="src",
                    type="synthetic_demo",
                    label="Clean 4-Stem Mix",
                    position={"x": 40, "y": 180},
                    params={"preset": "clean_studio", "duration_sec": 6.0, "sample_rate": 44100},
                ),
                GraphNode(id="hpss", type="hpss_split", label="Harmonic / Drum Split", position={"x": 310, "y": 180}),
                GraphNode(id="ms", type="mid_side_split", label="Mid/Side Vocal Focus", position={"x": 600, "y": 110}),
                GraphNode(id="xray", type="bleed_xray", label="Harmonic Bleed X-Ray", position={"x": 880, "y": 210}),
            ],
            edges=[
                GraphEdge(id="m1", source="src", source_port="audio", target="hpss", target_port="audio"),
                GraphEdge(id="m2", source="hpss", source_port="harmonic", target="ms", target_port="audio"),
                GraphEdge(id="m3", source="hpss", source_port="harmonic", target="xray", target_port="mix"),
                GraphEdge(id="m4", source="ms", source_port="stems", target="xray", target_port="stems"),
            ],
        ),
    ]
