"""Molecular structures with RDKit: a drawing, the formula and the functional groups.

RDKit is optional (``pip install 'stem-tutor[structures]'``); without it the tool
isn't registered and everything else works as before. Names come from a small
built-in table, because looking them up online would break the offline promise,
and guessing a structure from a name is what language models get wrong.
"""

from __future__ import annotations

import importlib.util
import re
from functools import lru_cache
from typing import Any, NamedTuple
from urllib.parse import quote

from pydantic import BaseModel, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult

MAX_SMILES = 300
MAX_ATOMS = 150


class Molecule(NamedTuple):
    smiles: str
    formula: str
    names: tuple[str, ...]  # the first is the display name


# fmt: off
MOLECULES: tuple[Molecule, ...] = (
    Molecule("C", "CH4", ("methane",)),
    Molecule("CC", "C2H6", ("ethane",)),
    Molecule("CCC", "C3H8", ("propane",)),
    Molecule("CCCC", "C4H10", ("butane",)),
    Molecule("C=C", "C2H4", ("ethene", "ethylene")),
    Molecule("CC=C", "C3H6", ("propene", "propylene")),
    Molecule("C#C", "C2H2", ("ethyne", "acetylene")),
    Molecule("C1CCCCC1", "C6H12", ("cyclohexane",)),
    Molecule("c1ccccc1", "C6H6", ("benzene",)),
    Molecule("Cc1ccccc1", "C7H8", ("toluene", "methylbenzene")),
    Molecule("C=Cc1ccccc1", "C8H8", ("styrene",)),
    Molecule("c1ccc2ccccc2c1", "C10H8", ("naphthalene",)),
    Molecule("CO", "CH4O", ("methanol",)),
    Molecule("CCO", "C2H6O", ("ethanol",)),
    Molecule("CC(C)O", "C3H8O", ("propan-2-ol", "isopropanol", "isopropyl alcohol")),
    Molecule("OCC(O)CO", "C3H8O3", ("glycerol",)),
    Molecule("OCCO", "C2H6O2", ("ethylene glycol", "ethane-1,2-diol")),
    Molecule("Oc1ccccc1", "C6H6O", ("phenol",)),
    Molecule("C=O", "CH2O", ("formaldehyde", "methanal")),
    Molecule("CC=O", "C2H4O", ("acetaldehyde", "ethanal")),
    Molecule("O=Cc1ccccc1", "C7H6O", ("benzaldehyde",)),
    Molecule("CC(C)=O", "C3H6O", ("acetone", "propanone")),
    Molecule("OC=O", "CH2O2", ("formic acid", "methanoic acid")),
    Molecule("CC(=O)O", "C2H4O2", ("acetic acid", "ethanoic acid")),
    Molecule("O=C(O)c1ccccc1", "C7H6O2", ("benzoic acid",)),
    Molecule("O=C(O)c1ccccc1O", "C7H6O3", ("salicylic acid",)),
    Molecule("CC(O)C(=O)O", "C3H6O3", ("lactic acid",)),
    Molecule("OC(=O)CC(O)(CC(=O)O)C(=O)O", "C6H8O7", ("citric acid",)),
    Molecule("OC(=O)C(=O)O", "C2H2O4", ("oxalic acid",)),
    Molecule("CCOC(C)=O", "C4H8O2", ("ethyl acetate", "ethyl ethanoate")),
    Molecule("CCOCC", "C4H10O", ("diethyl ether",)),
    Molecule("CN", "CH5N", ("methylamine",)),
    Molecule("Nc1ccccc1", "C6H7N", ("aniline",)),
    Molecule("c1ccncc1", "C5H5N", ("pyridine",)),
    Molecule("CC#N", "C2H3N", ("acetonitrile",)),
    Molecule("NC(N)=O", "CH4N2O", ("urea",)),
    Molecule("CC(N)=O", "C2H5NO", ("acetamide",)),
    Molecule("O=[N+]([O-])c1ccccc1", "C6H5NO2", ("nitrobenzene",)),
    Molecule("ClC(Cl)Cl", "CHCl3", ("chloroform", "trichloromethane")),
    Molecule("Clc1ccccc1", "C6H5Cl", ("chlorobenzene",)),
    Molecule("NCC(=O)O", "C2H5NO2", ("glycine",)),
    Molecule("CC(N)C(=O)O", "C3H7NO2", ("alanine",)),
    Molecule("CC(=O)Oc1ccccc1C(=O)O", "C9H8O4", ("aspirin", "acetylsalicylic acid")),
    Molecule("CC(=O)Nc1ccc(O)cc1", "C8H9NO2", ("paracetamol", "acetaminophen")),
    Molecule("CC(C)Cc1ccc(cc1)C(C)C(=O)O", "C13H18O2", ("ibuprofen",)),
    Molecule("Cn1cnc2c1c(=O)n(C)c(=O)n2C", "C8H10N4O2", ("caffeine",)),
    Molecule("OCC1OC(O)C(O)C(O)C1O", "C6H12O6", ("glucose",)),
)

# (name, SMARTS). Specific patterns, so an acid isn't also reported as an alcohol.
_GROUPS: tuple[tuple[str, str], ...] = (
    ("carboxylic acid", "[CX3](=O)[OX2H1]"),
    ("ester", "[CX3;!$(C(=O)[OH])](=O)[OX2H0][#6;!$(C=O)]"),
    ("amide", "[CX3](=O)[NX3;!$([N+])]"),
    ("aldehyde", "[$([CX3H1](=O)[#6]),$([CX3H2]=O)]"),
    ("ketone", "[#6][CX3](=O)[#6]"),
    ("phenol (hydroxyl on an aromatic ring)", "[OX2H1]c"),
    ("alcohol", "[OX2H1][CX4]"),
    ("ether", "[OX2H0]([#6;!$(C=O)])[#6;!$(C=O)]"),
    ("amine", "[NX3;H2,H1,H0;!$(N[#6]=[O,N,S]);!$(N[c]=[O,N]);!$([N+]);!$(NC#*);!n]"),
    ("nitrile", "[CX2]#[NX1]"),
    ("nitro", "[$([NX3](=O)=O),$([NX3+](=O)[O-])]"),
    ("halide", "[F,Cl,Br,I][#6]"),
    ("alkene (C=C)", "[CX3]=[CX3]"),
    ("alkyne (C≡C)", "[CX2]#[CX2]"),
)
# fmt: on

_BY_NAME = {name: m for m in MOLECULES for name in m.names}
_NAME_RE = re.compile(
    r"(?<![\w-])(" + "|".join(sorted(map(re.escape, _BY_NAME), key=len, reverse=True)) + r")(?!\w)",
    re.IGNORECASE,
)
_ASKS_RE = re.compile(
    r"\b(?:structure|structural|skeletal|draw|drawing|sketch|functional\s+groups?|SMILES)\b",
    re.IGNORECASE,
)
# Other kinds of structure, which this tool doesn't draw.
_OTHER_RE = re.compile(
    r"\b(?:lewis|dot|electron(?:ic)?|crystal|atomic|resonance|mechanism|orbitals?|synthes\w+)\b",
    re.IGNORECASE,
)
_SMILES_RE = re.compile(
    r"\bSMILES\b\s*(?:string|code|is|of|:|=)*\s*[`\"']?([A-Za-z0-9@+\-\[\]()=#$/\\.%]+)"
)


def rdkit_available() -> bool:
    return importlib.util.find_spec("rdkit") is not None


class StructureArgs(BaseModel):
    name: str | None = Field(
        None, max_length=80, description='A common name, e.g. "aspirin" or "acetic acid".'
    )
    smiles: str | None = Field(
        None,
        max_length=MAX_SMILES,
        description="A SMILES string, only if the student typed one. Otherwise use name.",
    )

    @model_validator(mode="after")
    def _exactly_one(self) -> StructureArgs:
        if (self.name is None) == (self.smiles is None):
            raise ValueError("give either name or smiles")
        return self


def _parse(smiles: str) -> Any:
    from rdkit import Chem, rdBase

    if len(smiles) > MAX_SMILES:
        raise ValueError("That SMILES string is too long.")
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles)
    if mol is None or mol.GetNumAtoms() == 0:
        raise ValueError(f"`{smiles}` isn't a valid SMILES string.")
    if mol.GetNumAtoms() > MAX_ATOMS:
        raise ValueError(f"That molecule is too large to draw (over {MAX_ATOMS} atoms).")
    return mol


def functional_groups(mol: Any) -> list[str]:
    from rdkit import Chem

    found = [name for name, smarts in _GROUPS if mol.HasSubstructMatch(Chem.MolFromSmarts(smarts))]
    if any(atom.GetIsAromatic() for atom in mol.GetAtoms()):
        found.append("aromatic ring")
    return found


@lru_cache(maxsize=128)
def draw_svg(smiles: str, width: int = 360, height: int = 260) -> str:
    """A skeletal drawing as SVG. Raises ``ValueError`` for a bad SMILES string."""
    from rdkit.Chem.Draw import rdMolDraw2D

    mol = _parse(smiles)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol)
    drawer.FinishDrawing()
    return str(drawer.GetDrawingText())


class StructureTool:
    name = "structure"
    description = (
        "Draws a molecule's skeletal structure and lists its formula, molar mass and "
        "functional groups, from a common name or a SMILES string."
    )
    subjects = frozenset({Subject.CHEM})
    args_model = StructureArgs

    def _args(self, question: str) -> StructureArgs | None:
        m = _SMILES_RE.search(question)
        # "SMILES notation" and "SMILES for ethanol" are words, not SMILES strings.
        if m and re.search(r"[A-Z\d]", m.group(1)):
            return StructureArgs(smiles=m.group(1).rstrip("."))
        if _ASKS_RE.search(question) and not _OTHER_RE.search(question):
            names = {m.group(1).lower() for m in _NAME_RE.finditer(question)}
            if len(names) == 1:  # comparing two molecules needs an explanation
                return StructureArgs(name=names.pop())
        return None

    def matches(self, question: str) -> bool:
        return self._args(question) is not None

    def run(self, question: str) -> ToolResult:
        args = self._args(question)
        if args is None:
            raise ValueError("Name one molecule, or give its SMILES string.")
        return self.invoke(args)

    def invoke(self, args: StructureArgs) -> ToolResult:
        from rdkit.Chem import Descriptors, rdMolDescriptors

        if args.name is not None:
            known = _BY_NAME.get(args.name.strip().lower())
            if known is None:
                raise ValueError(
                    f"I don't have the structure of {args.name!r}. "
                    "Give its SMILES string and I can draw it."
                )
            smiles, title = known.smiles, known.names[0].capitalize()
        else:
            assert args.smiles is not None
            smiles, title = args.smiles.strip(), "This molecule"

        mol = _parse(smiles)
        formula = rdMolDescriptors.CalcMolFormula(mol)
        mass = float(Descriptors.MolWt(mol))
        groups = functional_groups(mol)
        image = f"/v1/structures.svg?smiles={quote(smiles, safe='')}"
        if groups:
            listed = ", ".join(groups)
        elif set(re.findall(r"[A-Z][a-z]?", formula)) <= {"C", "H"}:
            listed = "none (a hydrocarbon)"
        else:
            listed = "none of the common ones"
        lines = [
            f"**{title}** is {formula}, {mass:.2f} g/mol.",
            f"![Skeletal structure of {title.lower()}, {formula}]({image})",
            f"**Functional groups:** {listed}",
            "Each corner or line end is a carbon atom. Hydrogens on carbon aren't drawn.",
            f"SMILES: `{smiles}`",
        ]
        return ToolResult(
            "\n\n".join(lines),
            data={
                "smiles": smiles,
                "formula": formula,
                "molar_mass_g_mol": round(mass, 3),
                "functional_groups": groups,
            },
        )
