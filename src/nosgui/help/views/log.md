# Tables read from a log

Some tasks print their numbers into the log instead of a file of their own. The window reads them from
`NoSpherA2.log` and shows the parts it finds, each behind a button above the table:

- **Natural charges**: see [charges](help:view-charges).
- **Atomic dipoles**: the Hirshfeld atoms' dipoles, with arrows on demand; see [charges](help:view-charges).
- **Interaction energy** of two molecules: see [interaction energies](help:view-interaction).
- **Intrinsic bond orbitals** and **IAO charges**: see [intrinsic bond orbitals](help:view-ibo).
- **Critical points**: see [critical points](help:view-critical-points).
- **Basins**: see [QTAIM and ELI-D basins](help:view-basins).
- **Rings**: how aromatic each ring is; see [aromaticity of rings](help:view-rings).
- **Potential and field** at the nuclei and bond points, with quadrupole couplings; see [potential and field gradient](help:view-fields).
- **Force constants** of the bonds, after a DUSK run with frequencies; see [force constants](help:view-force-constants).

When a task also wrote a JSON file of its results, that is read first. A log with none of these opens as plain text
(right-click a file in the Project tree › *Open table or text*); *Open as text* there shows the text of any log.
