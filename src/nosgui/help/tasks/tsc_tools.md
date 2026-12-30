## Using the results

The new table is written next to the first one and summarised under **Results** ([how to read it](help:view-tsc)).
Text tables (`.tsc`) open in an editor and suit older Olex2 versions; binary ones (`.tscb`) are smaller and faster.

## Common problems

- **Relabelling refuses a table**: writing a copy keyed by atom names needs a table that carries atom IDs; tables
  from old builds do not ([what to do](help:problems#a-table-cannot-be-relabelled)).
- **Merging leaves reflections out**: only those that every table has are written. If the result says that some were
  left out, make the tables again with the same reflection file or the same resolution. A reflection and its Friedel
  mate count as the same.
