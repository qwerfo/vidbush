# Drawing and placement faults found in the planned graphics

From the classic planner lane (parallel2) to the graphics lane (parallel3), 2026-12-24. Found in 16 clips rendered
over stored pictures from alaska_run3, dunkirk_prod1 and an invented script on coffee, by a reader who had not seen
the code. The plan side of each fault is already fixed on this branch. What follows sits in vidbush/mg and was not
touched. Shot numbers are those of the clip that showed the fault.

## Serious

1. **A panel covers a face or the thing it names.** The placement note said the position was clear in every case.
   - Renda clip (Alaska, 404 s): two ships in the picture. The panel "1.3 million gallons" sits on the Renda, and
     open ice at lower left stays empty. `subject_core` keeps only the strongest blob, so the second ship is not
     protected.
   - Fishing smacks clip (Dunkirk, 229 s): the list covers the face of a seated man and most of a second man for
     5 s. `_faces` found neither (caps, faces turned down).
   - 338,000 men clip (Dunkirk, 353 s): the panel covers the head of the second soldier.
   - November 2011 clip (Nome, 387 s): the panel covers the ship and the breaking wave and cuts a man's hat.
   - Idea: protect every strong blob instead of one, and heads found by a person detector, not only frontal faces.
2. **A panel with no clear place falls back to a full frame.** For one short row or one date this is an almost empty
   dark screen (May 24, 1940: a dot on a line for 4.7 s). A layout with fewer than two elements should be dropped, and
   the picture kept, when it cannot be placed.
3. **A sea route is a straight arc.** Aden to Amsterdam was drawn over Arabia and Europe and reads as a flight. The
   planner now leaves the line out when the arc crosses land. With a route that follows the coast it can come back.

## Smaller

4. **A panel opens at its final size and waits half empty** for its second row or bar, up to 4 s (Alaska and Texas,
   arabica and robusta, shoreline and Earth). It could grow with its rows, or show the label of the coming row faintly.
5. **A single short row stands in a large box.** `DataComp.share_start` is 0.32 x 0.30 of the frame whatever the text
   is. "338,000 men" needs about half of that, or type twice the size.
6. **A slow push of the picture runs under a fixed panel.** The cup clip starts clear and the panel touches the cup
   after 8 s. `choose` protects only the middle of the subject (`subject_heart`), so its growing edge is not seen.
7. **In a map that shrinks, labels show double for a moment** (Yellowstone and Yosemite, about 4.55 s), and a label can
   cover its own route when small (Red Devil).
8. **Overlay files are large.** The qtrle clips took about 150 MB per panel at 1080p: 15 of them filled 2.3 GB. A film
   with 25 graphics needs about 4 GB of work space for them.
9. **A panel stays about 2.5 s after its last word although it has long been whole** (`PANEL_HOLD_S`). On the Renda,
   338,000 men, November 2011 and 145 aircraft clips the extra time only hides the picture longer. Leaving 3 s after
   the panel is complete, and no sooner than 0.8 s after its last word, would do.

The same reader checked a second set of 16 after the plan fixes: 2 clips without a fault, 8 with small faults, 6 with a
serious one. Four of those six are fault 1 (list over a face, November 2011, 338,000 men, Renda).
