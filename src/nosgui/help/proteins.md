# Proteins, RNA and DNA

The 3D view draws macromolecules as ribbons, with a density surface coloured by the electrostatic potential over them.

## Open the structure

**File › Open** (Ctrl + O) takes `.pdb`, `.ent` and mmCIF files (`.cif`, `.mmcif`), also packed as `.gz`. You see
the **cartoon**: a wide ribbon for a helix, an arrow for a strand, a tube for the rest; for RNA and DNA a ribbon along
the backbone with a plate for every base. Ligands and ions are drawn as atoms.

A `.cif` of a crystal structure opens as a crystal, as always. The program tells the two apart by the file: a crystal
has fractional coordinates.

Helices and strands are those named in the file. When it names none, the program finds them from the hydrogen bonds
of the backbone (a simplified form of the DSSP method of Kabsch and Sander) and says so in the status bar. They can
differ from other programs' by a residue or two at the ends.

The first model of a file with several is shown, and of a residue with several positions only the first.

## What is drawn

**Display › Molecule and crystal**:

| Control | Choices |
|---|---|
| **Cartoon** | By chain, by helix, strand and coil, in one colour, or off |
| **Atoms** | Ligands and ions, all, or none |

Atoms can have the colours of their chains too: Display › Molecule and crystal › Colour, **Chain**.

## The potential on the density surface

1. Open the structure.
2. Open the cube of the electron density, then the cube of the electrostatic potential.
3. Click **Colour the surface by the potential** in the message that appears.

The program knows the two cubes by their names: `_rho` or `density`, and `_esp` or `potential`. With other names no
message appears: select the density and choose the potential under Display › Colour › **By property**.

This draws the surface where the density is 0.002 e/bohr³ as a clear skin, red where the potential is negative and
blue where it is positive. One Undo (Ctrl + Z) takes it back.

- **Colour range**: it starts at a round number that nearly all of the surface stays within. Change it under Display ›
  Colour › Range, **Fixed**. To compare two pictures, give both the same range.
- **See-through** (Display › Style): over a cartoon the nearest layer of the surface is drawn, so that the
  ribbons stay clear. It is denser where it turns away from you, which shows its outlines; those of layers further
  back show faintly. **Opacity** is that of a part you look at straight on. **Front and back** draws every layer.
- **Picture**: the export button of the 3D view, with a transparent background and the width of a journal column.
  Supersampling of 2 or more gives the smoothest surface.

The cubes must be in the same coordinates as the structure. If a cube lists atoms that lie elsewhere, the program says so.

The density and the potential are those of the atoms they were calculated for. Most files from crystallography lack
hydrogen atoms: add them with another program before you calculate anything from such a file.

## You do not need the potential as a cube

A cube holds the potential at every point of a box, but the picture needs it only on the surface. For a large
molecule, use the task [Electrostatic potential on the molecular surface](task:esp_surface) instead: it calculates the
potential only there. For a macromolecule choose **Density from**: *Predict it with a SALTED model*, and under
**Advanced settings** set **Potential: exact only within** to about 16 bohr.

Its result is a surface file (`.obj`) with its colours, which you open over the ribbons like a cube. It saves
computing time, not disk space: the task writes two such files, and for a very large structure each can be as large as
a cube or, on a fine grid, several times larger. Opening files of some gigabytes has not been tried.

If you do want cubes, 0.5 Å between the points is enough for this picture.

## Very large structures

Structures of millions of atoms open as ribbons within seconds. With more than 20,000 atoms shown, the graphics card
draws each atom and bond by itself instead of from triangles, which needs far less memory. Above a
million, only a part of them is drawn while you turn the view; the full picture is back as soon as you stop.

- **Bonds** are looked for when they are first needed: with several million atoms that takes some seconds.
  **Space-filling** atoms need none.
- **Labels** are not shown for more than 200,000 atoms at a time.
- **3D files** (glTF, OBJ and the like) hold triangles: above 400,000 atoms and bond halves the program asks you to show
  fewer. Pictures have no such limit.

A structure of 150,000 atoms with two cubes of 1.7 GB works. Cubes with more than 20 million points are kept in single
precision, and while you turn the view or drag a value their surface is drawn coarser. The isosurfaces of such a
potential itself are always drawn coarser. If there is not enough memory for a cube, the program says how much it needs.
