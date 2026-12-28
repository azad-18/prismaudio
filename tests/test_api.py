"""End-to-end FastAPI tests covering recipes, DAG execution, spectrograms, audio streaming, and ZIP export."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from prismaudio.main import app

client = TestClient(app)


def test_health_processors_and_recipes() -> None:
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["processor_count"] >= 18

    procs = client.get("/api/processors")
    assert procs.status_code == 200
    ids = {p["type_id"] for p in procs.json()}
    assert {"cascade_peel", "mid_side_split", "wiener_denoise", "spectral_patch", "bleed_xray", "health_analyze"} <= ids

    recipes = client.get("/api/recipes")
    assert recipes.status_code == 200
    assert len(recipes.json()) >= 4


def test_run_signature_recipe_and_fetch_artifacts() -> None:
    recipes = client.get("/api/recipes").json()
    sig = next(r for r in recipes if r["id"] == "vocal-peel-xray")
    # Shorten duration for snappy test execution
    for n in sig["nodes"]:
        if n["id"] == "src":
            n["params"]["duration_sec"] = 2.0
            n["params"]["sample_rate"] = 22050

    run_resp = client.post("/api/graph/run", json=sig)
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert data["status"] == "completed"
    assert data["results"]["xray"]["outputs"]["report"]["kind"] == "bleed_xray"
    assert data["results"]["xray"]["outputs"]["report"]["energy_conserved"] is True

    vox_id = data["results"]["peel"]["outputs"]["vocals"]["artifact_id"]

    # Stream PCM16 WAV
    wav_r = client.get(f"/api/artifacts/{vox_id}/audio")
    assert wav_r.status_code == 200
    assert wav_r.headers["content-type"].startswith("audio/")
    assert len(wav_r.content) > 1000

    # Spectrogram matrix
    sp_r = client.get(f"/api/artifacts/{vox_id}/spectrogram")
    assert sp_r.status_code == 200
    sp = sp_r.json()
    assert len(sp["matrix"]) == sp["freq_bins"]

    # Waveform peaks
    wf_r = client.get(f"/api/artifacts/{vox_id}/waveform?buckets=64")
    assert wf_r.status_code == 200
    assert len(wf_r.json()["peaks"]) == 64

    # ZIP export
    zip_r = client.post(
        "/api/artifacts/export-zip",
        json={"artifact_ids": [vox_id], "labels": {vox_id: "vocals"}},
    )
    assert zip_r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_r.content)) as zf:
        assert "vocals.wav" in zf.namelist()
