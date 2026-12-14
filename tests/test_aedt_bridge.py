import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from pyrf_mcp import ROOT
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import gaas_phemt, read_s2p
from pyrf_mcp.eda_bridge import aedt_circuit as bridge
from pyrf_mcp.instruments.vna_scpi import acquire, read_trace
from pyrf_mcp.rf_engine.matching import matched


@patch.object(bridge.importlib.util, "find_spec", side_effect=ModuleNotFoundError)
def test_unavailable(find: MagicMock, tmp_path: Path) -> None:
    result = bridge.verify(gaas_phemt(), [], 5.8e9, bridge.AedtSpec(), tmp_path)
    assert result["status"] == "unavailable" and ".[aedt]" in result["message"]
    assert not list(tmp_path.iterdir())
    find.assert_called_once()


def test_uninstalled_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANSYSEM_ROOT252", raising=False)
    with patch.object(bridge.importlib.util, "find_spec", return_value=True):
        assert bridge.availability(bridge.AedtSpec())["status"] == "unavailable"


def test_worker_logs_and_cleanup(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sdk = MagicMock()
    app = sdk.Circuit.return_value
    job = {"spec": {"non_graphical": False}, "parts": [], "ref_hz": 5.8e9}
    (tmp_path / "job.json").write_text(json.dumps(job))

    def banner(*args: object) -> None:
        sys.stdout.write("vendor banner\n")
        raise RuntimeError("no license")

    with (
        patch.dict(sys.modules, {"ansys.aedt.core": sdk}),
        patch.object(bridge, "draw", side_effect=banner),
        patch.object(bridge, "configure_logging"),
    ):
        with pytest.raises(RuntimeError, match="license"):
            bridge._worker(tmp_path)
    captured = capsys.readouterr()
    assert not captured.out and "vendor banner" in captured.err
    assert not sdk.settings.enable_screen_logs
    sdk.Circuit.assert_called_once_with(
        version="2025.2",
        design="RFMatch",
        new_desktop=True,
        non_graphical=False,
        close_on_exit=True,
    )
    app.release_desktop.assert_called_once_with(close_projects=True, close_desktop=True)


@patch.object(bridge, "availability", return_value={"status": "ready"})
def test_native_grid_import(available: MagicMock, tmp_path: Path) -> None:
    path = tmp_path / "vendor.s2p"
    path.write_text(
        "# GHZ S MA R 50\n1 .2 0 2 0 .01 0 .3 0\n2 .3 0 1.5 0 .01 0 .2 0\n"
        "!BEGIN NDATA\n.2 .4 .3 90 .2\n"
    )
    device = read_s2p(path)
    spec = bridge.AedtSpec(start_ghz=1, stop_ghz=2, points=2)
    with patch.object(bridge.subprocess, "run", side_effect=OSError("solver offline")) as launch:
        with pytest.raises(ValueError, match="Native S2P"):
            bridge.verify(device, [], 1.5e9, bridge.AedtSpec(), tmp_path, native_s2p=path)
        launch.assert_not_called()
        res = bridge.verify(device, [], 1.5e9, spec, tmp_path, native_s2p=path)
    assert res["status"] == "error" and "solver offline" in res["message"]
    folder = Path(res["directory"])
    job = json.loads((folder / "job.json").read_text())
    assert (folder / job["input_s2p"]).read_bytes() == path.read_bytes()
    assert launch.call_args.kwargs["cwd"] == folder
    assert available.call_count == 2


def test_schematic_build() -> None:
    app = MagicMock()
    sch = app.modeler.schematic

    def component(*, name: str, value: float, location: list[float], angle: int) -> MagicMock:
        dx, dy = (0.0, 0.00508) if angle else (0.00508, 0.0)
        c = MagicMock()
        c.pins = [MagicMock(location=[location[0] + k * dx, location[1] + k * dy]) for k in (-1, 1)]
        return c

    for create in (sch.create_inductor, sch.create_resistor, sch.create_capacitor):
        create.side_effect = component
    sch.create_gnd.return_value.pins = [MagicMock(location=[0.02794, 0.03302])]
    pins = [MagicMock(location=[0.15, 0.0762]), MagicMock(location=[0.16, 0.0762])]
    pins[0].name, pins[1].name = "1", "2"
    sch.create_touchstone_component.return_value.pins = pins
    parts = [
        Part(kind="C", placement="shunt", value=0.68e-12, q=120),
        Part(kind="L", placement="series", value=1.3e-9, q=38),
    ]
    bridge.draw(app, parts, 5.8e9, Path("device.s2p"))
    assert sch.create_interface_port.call_count == 2 and sch.create_gnd.call_count == 1
    assert sch.create_resistor.call_count == 2
    assert sch.create_resistor.call_args_list[0].kwargs["value"] == pytest.approx(
        parts[0].esr(5.8e9)
    )
    assert sch.create_wire.call_count >= 7


def test_sweep_and_data(tmp_path: Path) -> None:
    app = MagicMock()
    spec = bridge.AedtSpec()
    ref = gaas_phemt().at(spec.grid)
    setup = app.create_setup.return_value
    setup.props = {"SweepDefinition": {}}
    data = app.post.get_solution_data.return_value
    data.units_sweeps = {"Freq": "GHz"}

    def sample(term: str, formula: str) -> tuple[np.ndarray, np.ndarray]:
        value = ref.s[:, int(term[3]) - 1, int(term[6]) - 1]
        return ref.f / 1e9, value.real if formula == "real" else value.imag

    data.get_expression_data.side_effect = sample
    result = bridge.solve(app, spec, tmp_path)
    assert setup.props["SweepDefinition"]["Data"] == "LINC 5.5GHz 6.1GHz 61"
    assert bridge.compare(ref, result, 1e-8)["max_complex_error"] == 0
    data.units_sweeps = {"Freq": "Hz"}
    with pytest.raises(ValueError, match="grid"):
        bridge.solve(app, spec, tmp_path)


def test_reference_nexxim_export() -> None:
    path = ROOT / "docs" / "nexxim"
    job = json.loads((path / "job.json").read_text())
    net = read_s2p(path / "device.s2p")
    solved = read_s2p(path / "nexxim.s2p")
    expected = matched(net, [Part(**p) for p in job["parts"]], job["ref_hz"])
    assert bridge.compare(expected, solved, 1e-9)["status"] == "verified"
    assert bridge.compare(net, solved, 1e-4)["status"] == "mismatch"
    with pytest.raises(ValueError, match="grid"):
        bridge.compare(net, solved.at(5.8e9), 1e-3)


def test_missing_visa_and_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYRF_VNA_RESOURCE", "test")
    with patch.dict(sys.modules, {"pyvisa": None}):
        assert acquire()["status"] == "unavailable"
    device = MagicMock()
    device.query.return_value = "ASC"
    device.query_ascii_values.side_effect = [[1e9, 2e9], [1.0, 0.0, 0.0, 0.1]]
    result = read_trace(device)
    assert result["magnitude_db"] == pytest.approx([0.0, -20.0])
