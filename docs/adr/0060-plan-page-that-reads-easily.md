# 0060: A shopping list and guide that read easily

Grant, on the first version of the quantities and the build guide: "can you make the list more interesting to read. it is like a text book looking now."

## Decision

- **Shopping list:** a card per plant with a drawing, how many to buy, and five short facts. Materials get an icon. Everything can be ticked off.
- **Guide:** ten short steps in three stages, each with an icon. The longer detail sits behind "How to do it". Tips sit next to the stage they help with.
- **Path:** pick a material, see the cut through the ground, and set the length and width to see how much to buy. The amounts round up.
- The figures are the ones in ADR 0058. The drawings follow our own plant list: kind of plant, leaf and flower color, flowering months. They are simple
  drawings, not botanical ones. A plant that isn't on the list gets a plain sprig and no flowering months.
- Drawn in code (`web/plantart.js`). No picture files, no model call, no cost, and no photo rights to clear.
- Ticks are kept in the visitor's own browser. Nothing is sent to us.
- On paper every detail is open, and only the chosen path material is printed.

## Not changed

The whole-home plan keeps its tables. The rebate worksheet stays a table because it follows the City's form.
