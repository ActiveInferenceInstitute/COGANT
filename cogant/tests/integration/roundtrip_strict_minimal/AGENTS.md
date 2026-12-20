# Strict roundtrip fixture

Keep this control dependency-free. It exercises a single state carrier,
constructor, getter and update function through two forward passes and
one reverse synthesis. Extra Python files, imports or helper functions
change the graph. Run the two checks in [the fixture guide](README.md)
after edits.
