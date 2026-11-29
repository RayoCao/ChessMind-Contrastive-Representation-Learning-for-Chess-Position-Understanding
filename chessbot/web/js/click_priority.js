/**
 * Click-hit priority for the board (pure function, shared by the browser and the
 * Node tests).
 *
 * Background: piece meshes stand far above the board surface, so the ray to a
 * destination square often passes through a neighbouring piece first. Sorting
 * by distance then hands the hit to the piece — which reads as "it selected a
 * piece instead of moving" or "clicking the target does nothing".
 *
 * Fix: the scene also raycasts the board plane (boardSquare). Priority:
 *   1. a piece is selected and the hit square is legal        -> move
 *   2. a piece is selected and boardSquare is legal (occluded) -> move
 *   3. the hit square holds a friendly piece                  -> select
 *   4. no piece hit, but boardSquare holds a friendly piece    -> select
 *   5. anything else                                          -> clear
 *
 * @param {string|null} square   square from the combined pick (pieces first)
 * @param {{boardSquare?: string|null}|undefined} info  extra board-plane hit
 * @param {string|null} selected currently selected square
 * @param {Record<string, string[]>} legal legal moves {from: [to...]}
 * @returns {{kind:"move",from:string,to:string}|{kind:"select",square:string}|{kind:"clear"}}
 */
export function resolveSquareClick(square, info, selected, legal) {
  const boardSquare = (info && info.boardSquare) || null;
  const destinations = selected ? (legal[selected] || []) : [];
  if (selected) {
    if (square && destinations.includes(square)) {
      return { kind: "move", from: selected, to: square };
    }
    if (boardSquare && destinations.includes(boardSquare)) {
      return { kind: "move", from: selected, to: boardSquare };
    }
  }
  if (square && legal[square]) {
    return { kind: "select", square };
  }
  if (!square && boardSquare && legal[boardSquare]) {
    return { kind: "select", square: boardSquare };
  }
  return { kind: "clear" };
}
