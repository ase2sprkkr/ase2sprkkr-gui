"""Preset integration contracts shared by the two input editors."""


import pytest
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox
from ase2sprkkr import InputParameters
from ase2sprkkr.input_parameters.presets import PresetStore
from ase2sprkkr_gui.gui.dialogs.expert_input import InputParametersDialog
from ase2sprkkr_gui.gui.dialogs.guided_input import GuidedInputParametersDialog
from ase2sprkkr_gui.gui.flows import presets as preset_flows


@pytest.fixture
def store(tmp_path, monkeypatch):
    app = QApplication.instance()
    store = PresetStore(tmp_path)
    monkeypatch.setattr(preset_flows, "PresetStore", lambda: store)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: pytest.fail(str(args[-1])))
    yield store


@pytest.mark.parametrize("guided", [False, True])
def test_editor_preset_menus_apply_and_undo(store, guided, monkeypatch):
    original = InputParameters.for_task("DOS")
    original.ENERGY.NE.set(422)
    original.TAU.NKTAB.set(777)
    original.CONTROL.DATASET.set("my_dataset")
    dialog = (GuidedInputParametersDialog("dos", original) if guided
              else InputParametersDialog(original))
    assert not dialog.replace_preset_menu.isEnabled()
    assert not dialog.merge_preset_menu.isEnabled()
    source = InputParameters.for_task("DOS")
    source.ENERGY.NE.set(402)
    source.CONTROL.DATASET.set("from_preset")
    source.CONTROL.NOSYM = False
    session = dialog.session
    assert session.set_value(("CONTROL", "NOSYM"), False)
    assert session.result().CONTROL.NOSYM.is_set()
    session.undo_stack.undo()
    assert not session.result().CONTROL.NOSYM.is_set()
    source.save_preset("mesh", store=store)
    dialog._refresh_preset_menus()
    for clear_first, menu in ((False, dialog.merge_preset_menu),
                              (True, dialog.replace_preset_menu)):
        assert menu.isEnabled()
        action, = menu.actions()
        assert action.text() == "mesh"
        action.trigger()
        result = dialog.parameters()
        assert int(result.ENERGY.NE()[0]) == 402
        assert bool(result.TAU.NKTAB() != 777) == clear_first
        assert result.CONTROL.DATASET() == "my_dataset"
        assert result.CONTROL.NOSYM.is_set()
        assert session.undo_stack.count() == 1
        session.undo_stack.undo()
        assert not session.is_modified() and not session.result().CONTROL.NOSYM.is_set()
    session.undo_stack.redo()
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("resaved", True))
    assert preset_flows.save_preset(session, None)
    assert session.undo_stack.count() == session.undo_stack.index() == 1
    # Saving a separate preset does not change the calculation baseline.
    assert session.is_modified()
    target = InputParameters.for_task("DOS")
    target.CONTROL.NOSYM = True
    target.load_preset("resaved", clear_first=False, store=store)
    assert target.CONTROL.NOSYM() is False
    dialog.close()


def test_bsf_preset_family_discovery_and_task_switch(store):
    for task, name, ne in (("BSFEK", "ek", 250), ("BSFKK", "kk", 1)):
        source = InputParameters.for_task(task)
        source.ENERGY.NE.set([ne])
        source.save_preset(f"task:{task.lower()}.{name}", store=store)
    dialog = GuidedInputParametersDialog("bsf", InputParameters.for_task("BSFEK"))
    session = dialog.session
    names = ("task:bsfek.ek", "task:bsfkk.kk")
    assert preset_flows.available_presets(session) == names
    assert preset_flows.available_presets(session, compatible_tasks=("bsfkk",)) == names[1:]
    replace = dialog.replace_preset_menu.actions()
    merge = dialog.merge_preset_menu.actions()
    assert tuple(action.data() for action in replace) == names
    assert all(action.isEnabled() for action in replace)
    assert merge[0].isEnabled() and not merge[1].isEnabled()
    replace[1].trigger()
    assert dialog.parameters().task_name == "BSFKK"
    session.undo_stack.undo()
    assert dialog.parameters().task_name == "BSFEK"
    dialog.close()


def test_preset_labels_distinguish_owners_and_scopes():
    for names, labels in (
        (("task:arpes.default", "task:arpes.high_resolution"), ("default", "high_resolution")),
        (("input_parameters:bsf.mesh", "task:bsfek.mesh", "task:bsfkk.mesh"),
         ("mesh (BSF input parameters)", "mesh (BSFEK task)", "mesh (BSFKK task)")),
        (("input_parameters:arpes.mesh", "task:arpes.mesh"), ("mesh (input parameters)", "mesh (task)")),
    ):
        assert preset_flows.preset_labels(names) == dict(zip(names, labels))
