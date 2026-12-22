"""The RDKit structure tool."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stem_tutor.tools.base import ToolError, ToolInputError, ToolRegistry
from stem_tutor.tools.structures import MOLECULES, StructureTool, draw_svg, functional_groups
from stem_tutor.tools.testing import check_tool

pytest.importorskip("rdkit")
TOOL = StructureTool()


@pytest.mark.parametrize("molecule", MOLECULES, ids=lambda m: m.names[0])
def test_table_matches_rdkit(molecule: object) -> None:
    from rdkit import Chem
    from rdkit.Chem.rdMolDescriptors import CalcMolFormula

    assert CalcMolFormula(Chem.MolFromSmiles(molecule.smiles)) == molecule.formula  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("name", "groups"),
    [
        ("aspirin", {"carboxylic acid", "ester", "aromatic ring"}),
        ("paracetamol", {"amide", "phenol (hydroxyl on an aromatic ring)", "aromatic ring"}),
        ("ethanol", {"alcohol"}),
        ("acetone", {"ketone"}),
        ("acetaldehyde", {"aldehyde"}),
        ("formaldehyde", {"aldehyde"}),
        ("diethyl ether", {"ether"}),
        ("ethyl acetate", {"ester"}),
        ("aniline", {"amine", "aromatic ring"}),
        ("glycine", {"amine", "carboxylic acid"}),
        ("acetonitrile", {"nitrile"}),
        ("nitrobenzene", {"nitro", "aromatic ring"}),
        ("chloroform", {"halide"}),
        ("ethene", {"alkene (C=C)"}),
        ("ethyne", {"alkyne (C≡C)"}),
        ("urea", {"amide"}),
        ("butane", set()),
    ],
)
def test_functional_groups(name: str, groups: set[str]) -> None:
    from rdkit import Chem

    smiles = next(m.smiles for m in MOLECULES if name in m.names)
    assert set(functional_groups(Chem.MolFromSmiles(smiles))) == groups


@pytest.mark.parametrize(
    ("question", "smiles"),
    [
        ("Draw the structure of aspirin", "CC(=O)Oc1ccccc1C(=O)O"),
        ("What functional groups are in acetic acid?", "CC(=O)O"),
        ("Draw the molecule with SMILES CC(=O)O.", "CC(=O)O"),
        ("What is the SMILES for ethanol?", "CCO"),
        ("Show the skeletal structure of acetylsalicylic acid", "CC(=O)Oc1ccccc1C(=O)O"),
    ],
)
def test_questions(question: str, smiles: str) -> None:
    assert TOOL.matches(question)
    result = TOOL.run(question)
    assert result.data["smiles"] == smiles
    assert "/v1/structures.svg?smiles=" in result.answer


@pytest.mark.parametrize(
    "question",
    [
        "Why is phenol acidic?",
        "What does the SMILES notation mean?",
        "Draw the Lewis structure of methane",
        "Compare the structures of ethanol and phenol",
        "What is the crystal structure of NaCl?",
        "Draw the structure of unobtainium",
        "What is the boiling point of ethanol?",
    ],
)
def test_leaves_other_questions_alone(question: str) -> None:
    assert not TOOL.matches(question)


def test_typed_calls() -> None:
    registry = ToolRegistry([TOOL])
    data = registry.call("structure", {"name": "Benzene"}).data
    assert (data["formula"], data["molar_mass_g_mol"]) == ("C6H6", 78.114)
    for args in ({}, {"name": "benzene", "smiles": "C"}):
        with pytest.raises(ToolInputError):
            registry.call("structure", args)
    for args in ({"name": "unobtainium"}, {"smiles": "C1CC"}, {"smiles": "C" * 200}):
        with pytest.raises(ToolError):
            registry.call("structure", args)
    assert check_tool(TOOL) == []


def test_drawing_endpoint(client: TestClient) -> None:
    r = client.get("/v1/structures.svg", params={"smiles": "c1ccccc1O"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "<svg" in r.text
    bad = client.get("/v1/structures.svg", params={"smiles": "<script>alert(1)</script>"})
    assert bad.status_code == 422
    assert "<svg" in draw_svg("CCO")


def test_mcp_answers_have_no_broken_image() -> None:
    from stem_tutor.mcp.server import registry_tools

    (tool,) = registry_tools(ToolRegistry([TOOL]))
    result = tool.handler({"name": "ethanol"})
    assert "![" not in result.answer
    assert "C2H6O" in result.answer
