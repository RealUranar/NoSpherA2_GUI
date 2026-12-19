# Reading a form-factor table

Made by the Refinement tasks. The view does not list form factors (millions of numbers); it tells you whether the
table fits your structure.

- The **first line**: file name, its title and size.
- **Form factors for n atoms and m reflections**: n must equal the number of atoms in the asymmetric unit of your CIF
  (hydrogens included, every disorder part counted); m the reflections of your `.hkl` with their symmetry equivalents,
  or the full sphere to d_min.
- The **table**: one row per scatterer, with its label and element. *Scatterers are stored as hashed ids* means the
  table is keyed by atom ID (disorder tables are); *Form-factor table tools* writes a copy with the atom names.

Then use the file in Olex2: select it in the NoSpherA2 tab, or point `olex2.refine` at it, and refine as usual.
