/**
 * 棋盘点击的命中优先级（纯函数，浏览器与 Node 测试共用）。
 *
 * 背景：棋子网格高出棋盘一大截，点「落点格」时视线经常先穿过
 * 旁边的棋子，raycast 按距离排序会把命中判给棋子 —— 表现为
 * 「还没选就变成选棋子」或「点落点没反应」。
 *
 * 修复策略：scene 会额外拾取一次「棋盘格」（boardSquare），
 * 这里按以下优先级决定行为：
 *   1. 已选中棋子，且命中的格子是合法落点           → 走子
 *   2. 已选中棋子，棋盘格拾取是合法落点（被挡住时） → 走子
 *   3. 命中的格子有本方棋子（可选中）               → 选中
 *   4. 没点到棋子，但棋盘格有本方棋子               → 选中
 *   5. 其余                                         → 取消选中
 *
 * @param {string|null} square   综合拾取（棋子优先）得到的格子
 * @param {{boardSquare?: string|null}|undefined} info  附加的棋盘格拾取结果
 * @param {string|null} selected 当前已选中的格子
 * @param {Record<string, string[]>} legal 合法着法表 {起点: [落点...]}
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
