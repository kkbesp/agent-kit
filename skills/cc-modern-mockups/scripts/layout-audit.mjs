#!/usr/bin/env node
// Проверка осей и полей по замеру layout.jsx: node layout-audit.mjs <layout.tsv> [область,…]
// Ищет «почти выровненное» — то, что глаз читает как ошибку:
//   ось     — знак или текст стоит рядом с осью носителя, но не на ней (сдвиг от 0,5 pt до 12 % ширины);
//   край    — левые края соседних строк расходятся на 0,5–4 pt;
//   центры  — центрированные объекты одной плашки стоят на разных осях;
//   вылет   — объект выходит за край своей плашки.
// Плашка объекта — наименьший контур той же поверхности, который его целиком содержит.
import { readFileSync } from 'node:fs'

const EPS = 0.5
export function audit(tsv, only) {
  const rows = readFileSync(tsv, 'utf8').split('\n').filter(Boolean).map((l) => {
    const [board, path, kind, x0, y0, x1, y1, just, label] = l.split('\t')
    return { board, path, kind, x0: +x0, y0: +y0, x1: +x1, y1: +y1, just, label, cx: (+x0 + +x1) / 2, w: +x1 - +x0, h: +y1 - +y0 }
  }).filter((r) => r.kind !== 'none' && (!only || only.includes(r.board)))
    // Служебные кнопки конструктора над областью и всё, что целиком выше неё, в макет не попадают.
    .filter((r) => !/^Button /.test(r.label) && r.y1 > 0)
  // Поверхность — огибающая («…/») или вся область: координаты разных развёрток между собой не сравниваются.
  const surface = (r) => r.board + ' ' + (r.path.includes('/') ? r.path.slice(0, r.path.lastIndexOf('/')) : '')
  const bySurface = new Map()
  for (const r of rows) { const k = surface(r); if (!bySurface.has(k)) bySurface.set(k, []); bySurface.get(k).push(r) }
  const found = []
  const box = (p) => `[x ${p.x0}…${p.x1}, y ${p.y0}…${p.y1}]`
  const say = (rule, r, note) => found.push({ board: r.board, rule, path: r.path, label: r.label.slice(0, 44), note })
  for (const list of bySurface.values()) {
    // Тени, блики и безымянные контуры — оформление предмета, а не плашка носителя.
    const panels = list.filter((r) => r.kind === 'panel' && !/^(Shadows|Lights|gradient|Metal|none|nofill|path)/.test(r.label))
    const items = list.filter((r) => r.kind === 'text' || r.kind === 'sym' || r.kind === 'image')
    const groups = new Map()
    for (const it of items) {
      const inside = panels.filter((p) => p.x0 <= it.x0 + EPS && p.x1 >= it.x1 - EPS && p.y0 <= it.y0 + EPS && p.y1 >= it.y1 - EPS && p.w * p.h > it.w * it.h * 1.2)
      const panel = inside.sort((a, b) => a.w * a.h - b.w * b.h)[0]
      if (!panel) {
        // Вылет — объект пересекает край плашки (обрезан или свисает); подпись, стоящая отдельно, вылетом не считается.
        const cut = panels.filter((p) => p.w * p.h > it.w * it.h * 1.2).map((p) => {
          const ox = Math.min(p.x1, it.x1) - Math.max(p.x0, it.x0), oy = Math.min(p.y1, it.y1) - Math.max(p.y0, it.y0)
          return { p, share: ox > 0 && oy > 0 ? (ox * oy) / Math.max(it.w * it.h, 0.01) : 0 }
        }).filter((c) => c.share > 0.5 && c.share < 0.98).sort((x, y) => x.p.w * x.p.h - y.p.w * y.p.h)[0]
        if (cut) say('вылет', it, `x ${it.x0}…${it.x1}, y ${it.y0}…${it.y1} выходит за плашку ${box(cut.p)}`)
        continue
      }
      it.panel = panel
      if (!groups.has(panel)) groups.set(panel, [])
      groups.get(panel).push(it)
    }
    for (const [panel, its] of groups) {
      // Общий край с любой строкой той же поверхности — выравнивание по краю, а не «почти по центру».
      const sharesEdge = (it) => items.some((o) => o !== it && (Math.abs(o.x0 - it.x0) <= EPS || Math.abs(o.x1 - it.x1) <= EPS))
      for (const it of its) {
        const d = it.cx - panel.cx
        if (Math.abs(d) > EPS && Math.abs(d) <= panel.w * 0.12 && !sharesEdge(it)) say('ось', it, `центр ${it.cx.toFixed(1)}, ось плашки ${panel.cx.toFixed(1)} (${d > 0 ? '+' : ''}${d.toFixed(1)}) ${box(panel)}`)
      }
      const sorted = [...its].sort((a, b) => a.x0 - b.x0)
      for (let i = 1; i < sorted.length; i++) {
        const d = sorted[i].x0 - sorted[i - 1].x0
        const sameAxis = Math.abs(sorted[i].cx - sorted[i - 1].cx) <= EPS
        const sameRight = Math.abs(sorted[i].x1 - sorted[i - 1].x1) <= EPS
        if (d > EPS && d <= 4 && !sameAxis && !sameRight) say('край', sorted[i], `левый край ${sorted[i].x0}, рядом ${sorted[i - 1].x0} «${sorted[i - 1].label.slice(0, 24)}»`)
      }
      const centred = its.filter((it) => Math.abs(it.cx - panel.cx) <= panel.w * 0.12 && !sharesEdge(it))
      for (let i = 1; i < centred.length; i++) {
        const d = centred[i].cx - centred[0].cx
        if (Math.abs(d) > EPS) say('центры', centred[i], `центр ${centred[i].cx.toFixed(1)}, а у «${centred[0].label.slice(0, 24)}» ${centred[0].cx.toFixed(1)}`)
      }
    }
  }
  return found
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const found = audit(process.argv[2], process.argv[3] ? process.argv[3].split(',') : undefined)
  for (const f of found) console.log([f.board, f.rule, f.path, f.label, f.note].join('\t'))
  console.log(`замечаний к вёрстке: ${found.length}`)
  if (found.length) process.exit(1)
}
